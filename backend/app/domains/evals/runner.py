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

from app.domains.agents.llm import get_chat_model
from app.core.config import settings
from app.core.tracing import new_langfuse_handler, trace_config, trace_url_for

logger = logging.getLogger(__name__)


def resolve_eval_judge_model(
    configured_model: str | None, profile: str, include_sovereign: bool = False,
) -> str:
    """The model to use as the Ragas judge for one eval run."""
    from app.domains.agents.catalogue import DEFAULT_MODEL, SovereigntyViolation, validate_model_allowed

    if configured_model:
        try:
            validate_model_allowed(configured_model, profile, include_sovereign)
            return configured_model
        except SovereigntyViolation:
            logger.warning(
                "Configured eval judge model '%s' is no longer allowed under "
                "sovereignty profile '%s'; falling back to %s",
                configured_model, profile, DEFAULT_MODEL,
            )
    return DEFAULT_MODEL


def _get_ragas_llm(model_id: str):
    from ragas.llms import LangchainLLMWrapper
    return LangchainLLMWrapper(get_chat_model(model_id, temperature=0.0))


def _get_ragas_embeddings():
    from app.domains.knowledge.embeddings import ScalewayEmbeddings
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

    judge_model: resolved via resolve_eval_judge_model() by the caller (which
    has the tenant's LLMSettings in scope); defaults to DEFAULT_MODEL if not
    given, e.g. for direct/test callers that don't have a tenant in context.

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

    from app.domains.agents.catalogue import DEFAULT_MODEL
    from ragas.dataset_schema import SingleTurnSample
    from ragas.metrics import AnswerCorrectness, AnswerRelevancy, Faithfulness

    llm = _get_ragas_llm(judge_model or DEFAULT_MODEL)
    embeddings = _get_ragas_embeddings()

    sample = SingleTurnSample(
        user_input=question,
        response=actual_answer,
        reference=expected_answer,
        retrieved_contexts=retrieved_contexts,
    )

    async def _score_answer_correctness() -> float:
        try:
            from ragas.metrics._answer_similarity import AnswerSimilarity
            answer_similarity = AnswerSimilarity(embeddings=embeddings)
            ac = AnswerCorrectness(llm=llm, answer_similarity=answer_similarity)
            return float(await ac.single_turn_ascore(sample) or 0.0)
        except Exception:
            logger.exception("AnswerCorrectness failed")
            return 0.0

    async def _score_answer_relevancy() -> float:
        try:
            ar = AnswerRelevancy(llm=llm, embeddings=embeddings)
            return float(await ar.single_turn_ascore(sample) or 0.0)
        except Exception:
            logger.exception("AnswerRelevancy failed")
            return 0.0

    async def _score_faithfulness() -> float:
        try:
            f = Faithfulness(llm=llm)
            return float(await f.single_turn_ascore(sample) or 0.0)
        except Exception:
            logger.exception("Faithfulness failed")
            return 0.0

    metric_names = ["answer_correctness", "answer_relevancy"]
    scorers = [_score_answer_correctness(), _score_answer_relevancy()]
    if retrieved_contexts:
        metric_names.append("faithfulness")
        scorers.append(_score_faithfulness())
    else:
        logger.info("No retrieved contexts, skipping Faithfulness")

    scores = await asyncio.gather(*scorers)
    metrics: dict[str, float] = dict(zip(metric_names, scores))

    score = round(sum(metrics.values()) / len(metrics), 3) if metrics else 0.0

    return {
        "actual_answer": actual_answer,
        "retrieved_contexts": retrieved_contexts,
        "metrics": metrics,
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


async def get_latest_eval_status(db, agent_id: uuid.UUID, config_source: str) -> EvalStatus:
    """The most recent completed eval run for this agent + config_source, and
    whether it passed.

    has_run=False covers both "no completed run exists" and "a completed run
    exists but tested zero cases" (an empty test set) -- in both cases there
    is nothing to actually judge a publish against, so both should behave the
    same way to a caller deciding whether to gate.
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
