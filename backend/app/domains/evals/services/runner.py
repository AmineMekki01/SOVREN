"""Agent evaluation runner using Ragas metrics."""

import asyncio
import logging
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from types import ModuleType
from typing import Any

if "langchain_community.chat_models.vertexai" not in sys.modules:
    _fake_vertexai = ModuleType("langchain_community.chat_models.vertexai")
    _fake_vertexai.ChatVertexAI = None
    sys.modules["langchain_community.chat_models.vertexai"] = _fake_vertexai

from langchain_core.messages import HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.agents.runtime.llm import get_chat_model
from app.core.execution_context import (
    UsageMeterCallback,
    derive_context,
    reset_execution_context,
    set_execution_context,
)
from app.core.tracing import new_langfuse_handler, trace_config, trace_url_for
from app.models import AgentSkill

logger = logging.getLogger(__name__)


class EvalJudgeError(Exception):
    """A judge call failed after generation; partial agent output can remain useful."""

    def __init__(self, metric: str, partial_result: dict[str, Any] | None = None):
        self.partial_result = partial_result
        super().__init__(metric)


VERSION_SNAPSHOT_EXCLUDED_FIELDS = {
    "id", "tenant_id", "slug", "is_router", "beta_users",
    "created_at", "updated_at", "draft_config",
    "is_published", "published_at", "published_version_id",
}


async def snapshot_agent_config(db: AsyncSession, row: Any) -> dict[str, Any]:
    """Plain-dict snapshot of an AgentSettings row's live (non-draft, non-
    identity) fields, plus its currently assigned skill_ids -- shared by the
    version-history snapshot (admin.py) and the eval config hash
    (hash_agent_config) so both always agree on what "the live config"
    means. skill_ids isn't a column on AgentSettings (it lives on the
    AgentSkill join table) so it can't be picked up by the column loop
    below and has to be queried separately, same as the special-case
    handling in publish_agent/restore_agent_version. `row: AgentSettings`,
    typed Any to avoid a cross-domain import cycle (admin.py already
    imports from this module).
    """
    config = {
        c.name: getattr(row, c.name)
        for c in row.__table__.columns
        if c.name not in VERSION_SNAPSHOT_EXCLUDED_FIELDS
    }
    skill_ids = (await db.execute(
        select(AgentSkill.skill_id).where(AgentSkill.agent_slug == row.slug)
    )).scalars().all()
    # Stored as strings, matching the existing convention for skill_ids
    # elsewhere (draft_config, the /skills/assign request body) -- the raw
    # UUID objects AgentSkill.skill_id resolves to aren't JSON-serializable,
    # and this dict gets persisted straight into AgentVersion.config.
    config["skill_ids"] = sorted(str(sid) for sid in skill_ids)
    pins = (await db.execute(select(AgentSkill.skill_id, AgentSkill.revision).where(AgentSkill.agent_slug == row.slug))).all()
    config["skill_revisions"] = {str(id): revision for id, revision in pins if revision is not None}
    return config


def _hash_snapshot(value: Any) -> str:
    import hashlib
    import json

    canonical = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def hash_agent_config(config: dict[str, Any] | None) -> str:
    """Hash an agent configuration to detect changes since it was evaluated.

    The config_source label does not identify which draft or published config
    a run evaluated, so this hash supplies that fingerprint.
    """
    return _hash_snapshot(config or {})


def hash_eval_test_snapshot(snapshot: list[dict[str, Any]]) -> str:
    """Deterministic content hash of the tests frozen for an eval run."""
    return _hash_snapshot(snapshot)


def _get_ragas_llm(model_id: str):
    from ragas.llms import LangchainLLMWrapper
    llm = get_chat_model(model_id, temperature=0.0)
    raw = getattr(llm, "_model", llm)
    raw.callbacks = [UsageMeterCallback(model_id, operation="eval_judge")]
    return LangchainLLMWrapper(raw)


def _get_ragas_embeddings():
    from app.domains.knowledge.services.embeddings import ScalewayEmbeddings
    from ragas.embeddings import LangchainEmbeddingsWrapper

    return LangchainEmbeddingsWrapper(
        ScalewayEmbeddings()
    )


async def run_single_test(
    graph,
    agent_slug: str,
    question: str,
    expected_answer: str,
    judge_model: str | None = None,
) -> dict[str, Any]:
    """
    Run a single evaluation test against the provided agent graph.

    Returns a dict with:
    - actual_answer: str
    - retrieved_contexts: list[str]
    - metrics: dict[str, float]
    - score: float (mean of metrics)
    - duration_ms: int
    - trace_url: str | None (link to the full Langfuse trace, if tracing is enabled)
    """
    start_ms = int(time.time() * 1000)

    thread_id = f"eval-{uuid.uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}

    handler = new_langfuse_handler()
    if handler is not None:
        config = trace_config(config, agent_slug=agent_slug, tags=["eval"], handler=handler)

    test_ctx = derive_context(agent_slug=agent_slug)
    ctx_token = set_execution_context(test_ctx)
    owned_embeddings = None
    try:
        initial_state = {"messages": [HumanMessage(content=question)], "forced_agent": agent_slug}
        final_state = await graph.ainvoke(initial_state, config)

        duration_ms = int(time.time() * 1000) - start_ms

        messages = final_state.get("messages", [])
        actual_answer = ""
        for msg in reversed(messages):
            role = getattr(msg, "type", None) or getattr(msg, "role", None)
            if role in ("ai", "assistant"):
                content = getattr(msg, "content", "")
                if isinstance(content, str):
                    actual_answer = content
                elif isinstance(content, list):
                    actual_answer = "".join(
                        part.get("text", "")
                        for part in content
                        if isinstance(part, dict) and part.get("type") == "text"
                    )
                break

        tool_calls = [
            {"name": call.get("name"), "args": call.get("args") or {}}
            for msg in messages
            for call in (getattr(msg, "tool_calls", None) or [])
            if isinstance(call, dict)
        ]
        source_refs = [
            {"id": str(source["id"]), "rank": source.get("rank")}
            for source in (final_state.get("sources") or [])
            if isinstance(source, dict) and source.get("id")
        ]

        retrieved_contexts: list[str] = []
        for msg in messages:
            if getattr(msg, "name", None) == "retrieve":
                content = getattr(msg, "content", "") or ""
                if content:
                    retrieved_contexts.append(str(content))
                    logger.debug("Retrieved context from tool msg: %d chars", len(content))

        if not retrieved_contexts:
            sources = final_state.get("sources", []) or []
            for src in sources:
                if isinstance(src, dict):
                    chunk = src.get("chunk_text") or src.get("text", "")
                    if chunk:
                        retrieved_contexts.append(str(chunk))
                else:
                    text = getattr(src, "chunk_text", None) or getattr(src, "text", "")
                    if text:
                        retrieved_contexts.append(str(text))

        logger.info(
            "Eval contexts: count=%d, chars=%s",
            len(retrieved_contexts),
            [len(c) for c in retrieved_contexts],
        )

        partial_result = {
            "actual_answer": actual_answer,
            "retrieved_contexts": retrieved_contexts,
            "tool_calls": tool_calls,
            "sources": source_refs,
            "metrics": {},
            "details": {},
            "score": None,
            "duration_ms": duration_ms,
            "trace_url": trace_url_for(handler),
        }
        try:
            from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
            from ragas.dataset_schema import SingleTurnSample
            from ragas.metrics import AnswerCorrectness, AnswerRelevancy, Faithfulness

            llm = _get_ragas_llm(judge_model or DEFAULT_MODEL)
            embeddings = _get_ragas_embeddings()
            owned_embeddings = embeddings.embeddings
            sample = SingleTurnSample(
                user_input=question,
                response=actual_answer,
                reference=expected_answer,
                retrieved_contexts=retrieved_contexts,
            )
        except Exception as exc:
            raise EvalJudgeError("judge_setup", partial_result) from exc

        async def _score_answer_correctness() -> tuple[float, dict]:
            try:
                from ragas.metrics._answer_correctness import CorrectnessClassifier
                from ragas.metrics._answer_similarity import AnswerSimilarity

                analysis: list = []

                class CapturingClassifier(CorrectnessClassifier):
                    async def generate(self, *a, **kw):
                        out = await super().generate(*a, **kw)
                        analysis.append(out)
                        return out

                answer_similarity = AnswerSimilarity(embeddings=embeddings)
                ac = AnswerCorrectness(llm=llm, answer_similarity=answer_similarity)
                ac.correctness_prompt = CapturingClassifier()
                score = float(await ac.single_turn_ascore(sample) or 0.0)
                detail: dict = {}
                if analysis and analysis[-1] is not None:
                    classification = analysis[-1]
                    detail = {
                        key: [
                            {"statement": s.statement, "reason": s.reason}
                            for s in getattr(classification, key)
                        ]
                        for key in ("TP", "FP", "FN")
                    }
                return score, detail
            except Exception as exc:
                raise EvalJudgeError("answer_correctness") from exc

        async def _score_answer_relevancy() -> tuple[float, dict]:
            try:
                from ragas.metrics._answer_relevance import ResponseRelevancePrompt

                outputs: list = []

                class CapturingRelevancePrompt(ResponseRelevancePrompt):
                    async def generate_multiple(self, *a, **kw):
                        out = await super().generate_multiple(*a, **kw)
                        outputs.extend(out or [])
                        return out

                ar = AnswerRelevancy(llm=llm, embeddings=embeddings)
                ar.question_generation = CapturingRelevancePrompt()
                score = float(await ar.single_turn_ascore(sample) or 0.0)
                detail = {
                    "inferred_questions": [o.question for o in outputs if o],
                    "noncommittal": bool(outputs) and all(bool(o.noncommittal) for o in outputs),
                } if outputs else {}
                return score, detail
            except Exception as exc:
                raise EvalJudgeError("answer_relevancy") from exc

        async def _score_faithfulness() -> tuple[float, dict]:
            try:
                from ragas.metrics._faithfulness import NLIStatementPrompt

                verdicts_box: list = []

                class CapturingNliPrompt(NLIStatementPrompt):
                    async def generate(self, *a, **kw):
                        out = await super().generate(*a, **kw)
                        verdicts_box.append(out)
                        return out

                f = Faithfulness(llm=llm)
                f.nli_statements_prompt = CapturingNliPrompt()
                score = float(await f.single_turn_ascore(sample) or 0.0)
                detail: dict = {}
                if verdicts_box and verdicts_box[-1] is not None:
                    detail = {
                        "claims": [
                            {
                                "statement": s.statement,
                                "supported": bool(s.verdict),
                                "reason": s.reason,
                            }
                            for s in verdicts_box[-1].statements
                        ]
                    }
                return score, detail
            except Exception as exc:
                raise EvalJudgeError("faithfulness") from exc

        metric_names = ["answer_correctness", "answer_relevancy"]
        scorers = [_score_answer_correctness(), _score_answer_relevancy()]
        if retrieved_contexts:
            metric_names.append("faithfulness")
            scorers.append(_score_faithfulness())
        else:
            logger.info("No retrieved contexts, skipping Faithfulness")

        score_tasks = [asyncio.create_task(scorer) for scorer in scorers]
        try:
            scored = await asyncio.gather(*score_tasks)
        except BaseException as exc:
            for task in score_tasks:
                task.cancel()
            await asyncio.gather(*score_tasks, return_exceptions=True)
            if isinstance(exc, EvalJudgeError):
                exc.partial_result = partial_result
            raise
        metrics: dict[str, float] = {name: s for name, (s, _d) in zip(metric_names, scored)}
        details: dict[str, Any] = {
            name: d for name, (_s, d) in zip(metric_names, scored) if d
        }

        score = round(sum(metrics.values()) / len(metrics), 3) if metrics else 0.0
    finally:
        from app.domains.knowledge.services.embeddings import ScalewayEmbeddings
        try:
            if isinstance(owned_embeddings, ScalewayEmbeddings):
                await owned_embeddings.aclose()
        finally:
            reset_execution_context(ctx_token)

    return {
        "actual_answer": actual_answer,
        "retrieved_contexts": retrieved_contexts,
        "tool_calls": tool_calls,
        "sources": source_refs,
        "metrics": metrics,
        "details": details,
        "score": score,
        "duration_ms": duration_ms,
        "trace_url": trace_url_for(handler),
    }


@dataclass(frozen=True)
class EvalStatus:
    """Whether an agent's most recent eval run, for a given config_source,
    passed its own thresholds -- used to gate publishing (see admin_agents.py).
    """
    has_run: bool
    passed: bool | None
    run_id: uuid.UUID | None
    completed_at: datetime | None
    failing_metrics: dict[str, Any] | None = None


async def get_latest_eval_status(
    db, agent_id: uuid.UUID, config_source: str, current_config: dict[str, Any] | None = None,
    current_snapshot: dict[str, Any] | None = None,
) -> EvalStatus:
    """The most recent completed eval run for this agent + config_source, and
    whether it passed.

    has_run=False covers "no completed run exists", "a completed run exists
    but tested zero cases" (an empty test set), and -- when current_config is
    given -- "the latest run tested a since-edited version of this config" --
    in all three cases there is nothing valid to judge a publish against, so
    all three behave the same way to a caller deciding whether to gate.

    current_config is optional so existing callers/tests that only care about
    the config_source label keep working; the publish gate is the one caller
    that must pass it. A run with no stored config_hash (created before that
    column existed) is treated as unverifiable-but-trusted, not stale --
    there's no data to compare against, so the pre-existing config_source
    label is all there ever was for it.
    """
    from sqlalchemy import select

    from app.models import AgentEvalResult, AgentEvalRun

    run = await db.scalar(
        select(AgentEvalRun)
        .where(
            AgentEvalRun.agent_id == agent_id,
            AgentEvalRun.config_source == config_source,
            AgentEvalRun.status == "completed",
        )
        .order_by(AgentEvalRun.completed_at.desc())
        .limit(1)
    )
    if run is None:
        return EvalStatus(has_run=False, passed=None, run_id=None, completed_at=None)

    if run.config_snapshot is not None:
        if current_snapshot is not None and run.config_hash != hash_agent_config(current_snapshot):
            return EvalStatus(has_run=False, passed=None, run_id=None, completed_at=None)
    elif current_config is not None and run.config_hash is not None:
        if run.config_hash != hash_agent_config(current_config):
            return EvalStatus(has_run=False, passed=None, run_id=None, completed_at=None)

    results = (
        await db.execute(select(AgentEvalResult).where(AgentEvalResult.run_id == run.id))
    ).scalars().all()
    if not results:
        return EvalStatus(has_run=False, passed=None, run_id=None, completed_at=None)

    passed = all(r.passed for r in results)
    failing_metrics = None
    if not passed:
        failing_metrics = {
            str(r.test_id): {"score": r.score, "metric_passes": r.metric_passes}
            for r in results
            if not r.passed
        }

    return EvalStatus(
        has_run=True,
        passed=passed,
        run_id=run.id,
        completed_at=run.completed_at,
        failing_metrics=failing_metrics,
    )
