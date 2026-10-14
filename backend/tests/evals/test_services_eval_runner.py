"""Tests for eval runner service – mocked LLM graph and Ragas metrics."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage
from app.domains.knowledge.services.embeddings import ScalewayEmbeddings

pytestmark = pytest.mark.asyncio


async def test_run_single_test_basic():
    from app.domains.evals.services import runner as eval_runner

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [
            HumanMessage(content="What is the policy?"),
            AIMessage(content="The policy is 30 days."),
        ],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings") as mock_embeddings, \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness") as mock_f_cls, \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(return_value=0.85)
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_f_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()
        owned_embeddings = ScalewayEmbeddings()
        mock_embeddings.return_value.embeddings = owned_embeddings

        result = await eval_runner.run_single_test(
            fake_graph,
            "hr",
            "What is the policy?",
            "The policy is 30 days.",
        )

        assert result["actual_answer"] == "The policy is 30 days."
        assert owned_embeddings._async_client.is_closed
        assert owned_embeddings._sync_client.is_closed
        assert "answer_correctness" in result["metrics"]
        assert "answer_relevancy" in result["metrics"]
        assert result["score"] > 0
        assert result["duration_ms"] >= 0
        assert result["trace_url"] is None  # no Langfuse configured in tests


async def test_run_single_test_includes_trace_url_when_tracing_enabled():
    """When Langfuse is enabled, run_single_test should surface a trace link
    built from the fresh per-call handler's last_trace_id, so an eval result
    can link straight to the exact trace for that test."""
    from app.domains.evals.services import runner as eval_runner

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [
            HumanMessage(content="What is the policy?"),
            AIMessage(content="The policy is 30 days."),
        ],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    fake_handler = MagicMock()
    fake_handler.last_trace_id = "abc123"

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings"), \
         patch("app.domains.evals.services.runner.new_langfuse_handler", return_value=fake_handler), \
         patch("app.domains.evals.services.runner.trace_url_for", return_value="http://localhost:3000/trace/abc123"), \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness") as mock_f_cls, \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(return_value=0.85)
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_f_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()

        result = await eval_runner.run_single_test(
            fake_graph, "hr", "What is the policy?", "The policy is 30 days.",
        )

        assert result["trace_url"] == "http://localhost:3000/trace/abc123"


async def test_run_single_test_tags_trace_with_tenant_id():
    """Ensure the eval trace is tagged with the tenant ID so get_trace_detail() can find it."""
    import uuid as uuid_module

    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.domains.evals.services import runner as eval_runner

    tenant_id = uuid_module.uuid4()
    token = set_current_tenant(tenant_id)

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [
            HumanMessage(content="What is the policy?"),
            AIMessage(content="The policy is 30 days."),
        ],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    fake_handler = MagicMock()
    fake_handler.last_trace_id = "abc123"

    try:
        with patch("app.domains.evals.services.runner._get_ragas_llm"), \
             patch("app.domains.evals.services.runner._get_ragas_embeddings"), \
             patch("app.domains.evals.services.runner.new_langfuse_handler", return_value=fake_handler), \
             patch("ragas.dataset_schema.SingleTurnSample"), \
             patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
             patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
             patch("ragas.metrics.Faithfulness"), \
             patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

            mock_metric = MagicMock()
            mock_metric.single_turn_ascore = AsyncMock(return_value=0.85)
            mock_ac_cls.return_value = mock_metric
            mock_ar_cls.return_value = mock_metric
            mock_as_cls.return_value = MagicMock()

            await eval_runner.run_single_test(
                fake_graph, "hr", "What is the policy?", "The policy is 30 days.",
            )
    finally:
        reset_current_tenant(token)

    call_config = fake_graph.ainvoke.call_args[0][1]
    assert call_config["callbacks"] == [fake_handler]
    assert f"tenant:{tenant_id}" in call_config["metadata"]["langfuse_tags"]
    assert "eval" in call_config["metadata"]["langfuse_tags"]
    assert "hr" in call_config["metadata"]["langfuse_tags"]


async def test_run_single_test_with_retrieved_contexts_from_tool():
    from app.domains.evals.services import runner as eval_runner

    tool_msg = MagicMock()
    tool_msg.name = "retrieve"
    tool_msg.content = "Policy document content"

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [
            HumanMessage(content="What is the policy?"),
            tool_msg,
            AIMessage(content="The policy is 30 days."),
        ],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings"), \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness") as mock_f_cls, \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(return_value=0.9)
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_f_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()

        result = await eval_runner.run_single_test(
            fake_graph, "hr", "question", "answer"
        )
        assert len(result["retrieved_contexts"]) == 1
        assert result["retrieved_contexts"][0] == "Policy document content"
        assert "faithfulness" in result["metrics"]


async def test_run_single_test_with_sources_list():
    from app.domains.evals.services import runner as eval_runner

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [
            HumanMessage(content="question"),
            AIMessage(content="answer"),
        ],
        "sources": [
            {"chunk_text": "source chunk 1"},
            {"text": "source chunk 2"},
        ],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings"), \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness") as mock_f_cls, \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(return_value=0.8)
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_f_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()

        result = await eval_runner.run_single_test(
            fake_graph, "hr", "question", "answer"
        )
        assert len(result["retrieved_contexts"]) == 2
        assert result["retrieved_contexts"][0] == "source chunk 1"
        assert result["retrieved_contexts"][1] == "source chunk 2"


async def test_run_single_test_metric_exception_raises_judge_error():
    """A scorer/judge failure must surface as EvalJudgeError so the task
    records status=judge_failed - never silently scored as 0."""
    from app.domains.evals.services import runner as eval_runner
    from app.domains.evals.services.runner import EvalJudgeError

    fake_graph = MagicMock()
    fake_final_state = {
        "messages": [HumanMessage(content="q"), AIMessage(content="a")],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings") as mock_embeddings, \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness"), \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(side_effect=Exception("LLM error"))
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()
        owned_embeddings = ScalewayEmbeddings()
        mock_embeddings.return_value.embeddings = owned_embeddings

        with pytest.raises(EvalJudgeError) as exc_info:
            await eval_runner.run_single_test(
                fake_graph, "hr", "q", "a"
            )

        assert exc_info.value.partial_result["actual_answer"] == "a"
        assert exc_info.value.partial_result["score"] is None
        assert owned_embeddings._async_client.is_closed
        assert owned_embeddings._sync_client.is_closed


async def test_run_single_test_content_as_list():
    from app.domains.evals.services import runner as eval_runner

    fake_graph = MagicMock()
    ai_msg = MagicMock()
    ai_msg.type = "ai"
    ai_msg.role = "assistant"
    ai_msg.content = [{"type": "text", "text": "List answer"}]

    fake_final_state = {
        "messages": [HumanMessage(content="q"), ai_msg],
        "sources": [],
    }
    fake_graph.ainvoke = AsyncMock(return_value=fake_final_state)

    with patch("app.domains.evals.services.runner._get_ragas_llm"), \
         patch("app.domains.evals.services.runner._get_ragas_embeddings"), \
         patch("ragas.dataset_schema.SingleTurnSample"), \
         patch("ragas.metrics.AnswerCorrectness") as mock_ac_cls, \
         patch("ragas.metrics.AnswerRelevancy") as mock_ar_cls, \
         patch("ragas.metrics.Faithfulness"), \
         patch("ragas.metrics._answer_similarity.AnswerSimilarity") as mock_as_cls:

        mock_metric = MagicMock()
        mock_metric.single_turn_ascore = AsyncMock(return_value=0.7)
        mock_ac_cls.return_value = mock_metric
        mock_ar_cls.return_value = mock_metric
        mock_as_cls.return_value = MagicMock()

        result = await eval_runner.run_single_test(
            fake_graph, "hr", "q", "a"
        )
        assert result["actual_answer"] == "List answer"


async def _seed_agent(session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        agent = AgentSettings(slug="hr", name="HR")
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        return agent


async def _seed_run(session_factory, agent_id, *, config_source, status, results_passed, config_hash=None):
    """results_passed: list of bools, one AgentEvalResult per entry. Empty
    list means a completed run with zero results (an empty test set)."""
    from datetime import datetime, timezone

    from app.models import AgentEvalResult, AgentEvalRun, AgentEvalTest, AgentEvalTestSet

    async with session_factory() as session:
        test_set = AgentEvalTestSet(agent_id=agent_id, name="Set", created_by="a@b.com")
        session.add(test_set)
        await session.flush()

        run = AgentEvalRun(
            agent_id=agent_id, name="run", status=status, config_source=config_source,
            created_by="a@b.com", config_hash=config_hash,
            completed_at=datetime.now(timezone.utc) if status == "completed" else None,
        )
        session.add(run)
        await session.flush()

        for passed in results_passed:
            test = AgentEvalTest(test_set_id=test_set.id, question="q", expected_answer="a")
            session.add(test)
            await session.flush()
            session.add(AgentEvalResult(
                run_id=run.id, test_id=test.id, score=1.0 if passed else 0.0, passed=passed,
            ))
        await session.commit()
        await session.refresh(run)
        return run


async def test_get_latest_eval_status_no_run_at_all(session_factory):
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published")

    assert status.has_run is False
    assert status.passed is None


async def test_get_latest_eval_status_empty_test_set_counts_as_no_run(session_factory):
    """A completed run with zero results (an empty test set) has nothing to
    judge a publish against -- same as no run existing at all."""
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(session_factory, agent.id, config_source="published", status="completed", results_passed=[])

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published")

    assert status.has_run is False


async def test_get_latest_eval_status_all_passed(session_factory):
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[True, True],
    )

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published")

    assert status.has_run is True
    assert status.passed is True
    assert status.failing_metrics is None


async def test_get_latest_eval_status_one_failure_fails_the_run(session_factory):
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[True, False],
    )

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published")

    assert status.has_run is True
    assert status.passed is False
    assert len(status.failing_metrics) == 1


async def test_get_latest_eval_status_ignores_non_completed_runs(session_factory):
    """A still-running or failed-to-execute eval run isn't a verdict on the
    agent's quality -- it must not gate a publish either way."""
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(session_factory, agent.id, config_source="published", status="running", results_passed=[])

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published")

    assert status.has_run is False


async def test_get_latest_eval_status_is_scoped_to_config_source(session_factory):
    """A failing run recorded against the published config must not surface
    when checking the draft config_source, and vice versa."""
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[False],
    )

    async with session_factory() as session:
        draft_status = await get_latest_eval_status(session, agent.id, "draft")
        published_status = await get_latest_eval_status(session, agent.id, "published")

    assert draft_status.has_run is False
    assert published_status.has_run is True
    assert published_status.passed is False


async def test_get_latest_eval_status_ignores_a_passing_run_whose_config_hash_no_longer_matches(session_factory):
    """Regression: config_source ("published"/"draft") is just a label
    shared by every run against that slot, not a fingerprint of what was
    actually being tested -- a passing run must not be trusted once the
    config it graded has since changed."""
    from app.domains.evals.services.runner import get_latest_eval_status, hash_agent_config

    agent = await _seed_agent(session_factory)
    tested_config = {"system_prompt": "old prompt"}
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[True, True], config_hash=hash_agent_config(tested_config),
    )

    current_config = {"system_prompt": "new prompt, never evaluated"}
    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published", current_config)

    assert status.has_run is False


async def test_get_latest_eval_status_trusts_a_passing_run_whose_config_hash_still_matches(session_factory):
    from app.domains.evals.services.runner import get_latest_eval_status, hash_agent_config

    agent = await _seed_agent(session_factory)
    tested_config = {"system_prompt": "unchanged prompt"}
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[True, True], config_hash=hash_agent_config(tested_config),
    )

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published", dict(tested_config))

    assert status.has_run is True
    assert status.passed is True


async def test_get_latest_eval_status_trusts_a_run_with_no_stored_hash(session_factory):
    """Runs created before config_hash existed have nothing to compare
    against -- treated as trusted (the pre-existing behavior), not stale."""
    from app.domains.evals.services.runner import get_latest_eval_status

    agent = await _seed_agent(session_factory)
    await _seed_run(
        session_factory, agent.id, config_source="published", status="completed",
        results_passed=[True], config_hash=None,
    )

    async with session_factory() as session:
        status = await get_latest_eval_status(session, agent.id, "published", {"system_prompt": "anything"})

    assert status.has_run is True
    assert status.passed is True
