"""Tests for eval_tasks _run_evaluation – mocked DB and runtime."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

pytestmark = pytest.mark.asyncio

EMPTY_SNAPSHOT = {"agents": [], "skills_map": {}, "workflows": {}, "tool_definitions": {}}


async def test_run_evaluation_run_not_found():
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=None)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(uuid.uuid4()), None)


async def test_run_evaluation_agent_not_found():
    run_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = uuid.uuid4()

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, None])
    mock_session.commit = AsyncMock()

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_session.commit.assert_called()
        assert mock_run.status == "failed"
        assert mock_run.error_code == "agent_unavailable"


async def test_run_evaluation_no_tests():
    run_id = uuid.uuid4()
    agent_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = agent_id
    mock_run.config_snapshot = EMPTY_SNAPSHOT
    mock_run.test_snapshot = None

    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = None
    mock_agent.published_version_id = None

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = []
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="mistral-small-2603"), \
         patch("app.domains.evals.tasks.snapshot_agent_config", return_value={}):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        calls = mock_session.commit.call_args_list
        assert len(calls) >= 2


async def test_run_evaluation_with_tests():
    run_id = uuid.uuid4()
    agent_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = agent_id
    mock_run.config_snapshot = EMPTY_SNAPSHOT
    mock_run.test_snapshot = None
    mock_run.thresholds = {"answer_correctness": 0.7}

    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = None
    mock_agent.published_version_id = None

    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "What is the policy?"
    mock_test.expected_answer = "30 days"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()
    mock_session.add = MagicMock()

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [mock_test]
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_done = MagicMock()
    mock_done.all.return_value = []
    mock_session.scalars = AsyncMock(return_value=mock_done)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="mistral-small-2603"), \
         patch("app.domains.evals.tasks.snapshot_agent_config", return_value={}):

        mock_run_test.return_value = {
            "actual_answer": "The policy is 30 days.",
            "retrieved_contexts": ["context1"],
            "metrics": {"answer_correctness": 0.85, "answer_relevancy": 0.6},
            "score": 0.85,
            "duration_ms": 150,
        }

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_run_test.assert_called_once()
        mock_session.add.assert_called_once()
        assert mock_session.commit.call_count >= 3


async def test_run_evaluation_uses_draft_config_when_present():
    """Regression: the use_draft branch referenced `session_factory`, a name
    never defined anywhere in this module  a plain NameError on every eval
    run against an agent with a pending draft. Fixed to use the already 
    imported tenant_scoped_session, matching how every other
    build_graph_config call site (admin_agents.py, chat.py) is RLS-scoped."""
    run_id = uuid.uuid4()
    agent_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = agent_id
    mock_run.config_snapshot = None
    mock_run.test_snapshot = None
    mock_run.thresholds = {}

    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = {"system_prompt": "draft prompt"}
    mock_agent.published_version_id = None

    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "What is the policy?"
    mock_test.expected_answer = "30 days"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()
    mock_session.add = MagicMock()

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [mock_test]
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_done = MagicMock()
    mock_done.all.return_value = []
    mock_session.scalars = AsyncMock(return_value=mock_done)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    mock_graph = MagicMock()

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.agents.runtime.loader.load_graph_config_data", new_callable=AsyncMock) as mock_build_config, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=mock_graph) as mock_build_graph, \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="mistral-small-2603"):

        mock_build_config.return_value = EMPTY_SNAPSHOT
        mock_run_test.return_value = {
            "actual_answer": "The policy is 30 days.",
            "retrieved_contexts": [],
            "metrics": {"answer_correctness": 0.9},
            "score": 0.9,
            "duration_ms": 100,
        }

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_build_config.assert_called_once()
        mock_build_graph.assert_called_once()
        assert mock_run_test.call_args.kwargs["graph"] is mock_graph
        assert mock_run_test.call_args.kwargs["agent_slug"] == "hr"
        assert mock_run_test.call_args.kwargs["question"] == "What is the policy?"


async def test_run_evaluation_test_exception_handled():
    run_id = uuid.uuid4()
    agent_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = agent_id
    mock_run.config_snapshot = EMPTY_SNAPSHOT
    mock_run.test_snapshot = None
    mock_run.thresholds = {}

    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = None
    mock_agent.published_version_id = None

    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "What?"
    mock_test.expected_answer = "Answer"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()
    mock_session.add = MagicMock()

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [mock_test]
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_done = MagicMock()
    mock_done.all.return_value = []
    mock_session.scalars = AsyncMock(return_value=mock_done)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="mistral-small-2603"), \
         patch("app.domains.evals.tasks.snapshot_agent_config", return_value={}):

        mock_run_test.side_effect = Exception("LLM timeout")

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_session.add.assert_called_once()
        result_arg = mock_session.add.call_args.args[0]
        assert result_arg.actual_answer is None
        assert result_arg.score is None
        assert result_arg.passed is None
        assert result_arg.status == "generation_failed"


async def test_run_evaluation_outer_exception_marks_failed_and_reraises():
    """Retryable infra failure: the run row is marked failed with a typed
    error code AND the exception propagates so Celery's retry can fire."""
    run_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.status = "running"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[Exception("DB connection lost"), mock_run])
    mock_session.commit = AsyncMock()

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf):
        from app.domains.evals.tasks import _run_evaluation
        with pytest.raises(Exception, match="DB connection lost"):
            await _run_evaluation(str(run_id), None)

    assert mock_run.status == "failed"
    assert mock_run.error_code == "internal_error"


async def test_run_evaluation_outer_exception_non_retryable_does_not_raise():
    """Non-retryable failures (e.g. provider auth) mark the run failed but
    do not propagate - Celery must not retry them."""

    class AuthenticationError(Exception):
        pass

    run_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.status = "running"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[AuthenticationError("bad key"), mock_run])
    mock_session.commit = AsyncMock()

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

    assert mock_run.status == "failed"
    assert mock_run.error_code == "provider_unavailable"


async def test_run_evaluation_exits_early_when_run_already_cancelled():
    """A run cancelled while queued must not start any test once the worker
    picks it up."""
    run_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.status = "cancelled"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(return_value=mock_run)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test:
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_run_test.assert_not_called()


async def test_run_evaluation_stops_after_cancel_between_tests():
    """The cancel endpoint flips run.status; the worker re-reads it before
    each test and must not overwrite the terminal state."""
    run_id = uuid.uuid4()
    mock_run = MagicMock()
    mock_run.id = run_id
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = uuid.uuid4()
    mock_run.config_snapshot = EMPTY_SNAPSHOT
    mock_run.test_snapshot = None
    mock_run.thresholds = {}

    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = None
    mock_agent.published_version_id = None

    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "Q?"
    mock_test.expected_answer = "A"

    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.refresh = AsyncMock(
        side_effect=lambda obj: setattr(obj, "status", "cancelled") if obj is mock_run else None
    )

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [mock_test]
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_done = MagicMock()
    mock_done.all.return_value = []
    mock_session.scalars = AsyncMock(return_value=mock_done)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="mistral-small-2603"), \
         patch("app.domains.evals.tasks.snapshot_agent_config", return_value={}):

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(run_id), None)

        mock_run_test.assert_not_called()
        assert mock_run.status == "cancelled"


def _mock_session_for_run(mock_run, mock_agent, tests, done_ids=()):
    """Session mock wired for _run_evaluation: get() -> run, agent, agent;
    execute() -> tests; scalars() -> already-recorded test_ids."""
    mock_session = AsyncMock()
    mock_session.get = AsyncMock(side_effect=[mock_run, mock_agent, mock_agent])
    mock_session.commit = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.refresh = AsyncMock()

    mock_execute = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = tests
    mock_execute.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_execute)

    mock_done = MagicMock()
    mock_done.all.return_value = list(done_ids)
    mock_session.scalars = AsyncMock(return_value=mock_done)

    mock_sf = MagicMock()
    mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)
    return mock_session, mock_sf


def _mock_run_obj(snapshot=EMPTY_SNAPSHOT):
    mock_run = MagicMock()
    mock_run.id = uuid.uuid4()
    mock_run.tenant_id = uuid.uuid4()
    mock_run.agent_id = uuid.uuid4()
    mock_run.status = "pending"
    mock_run.config_snapshot = snapshot
    mock_run.test_snapshot = None
    mock_run.test_hash = None
    mock_run.thresholds = {}
    return mock_run


def _mock_agent_obj():
    mock_agent = MagicMock()
    mock_agent.slug = "hr"
    mock_agent.is_published = True
    mock_agent.draft_config = None
    mock_agent.published_version_id = None
    return mock_agent


async def test_run_evaluation_uses_snapshot_without_live_load():
    """Queued test data is used even if the source test changes or disappears."""
    from app.domains.evals.services.runner import hash_eval_test_snapshot

    mock_run = _mock_run_obj()
    mock_agent = _mock_agent_obj()
    test_id = uuid.uuid4()
    mock_run.test_snapshot = [{
        "id": str(test_id),
        "test_set_id": str(uuid.uuid4()),
        "question": "Frozen question",
        "expected_answer": "Frozen expected answer",
        "assertions": {},
    }]
    mock_run.test_hash = hash_eval_test_snapshot(mock_run.test_snapshot)
    mock_test = MagicMock()
    mock_test.id = test_id
    mock_test.question = "Changed live question"
    mock_test.expected_answer = "Changed live expected answer"

    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [mock_test])
    mock_session.execute = AsyncMock(side_effect=AssertionError("live tests must not be loaded"))
    mock_graph = MagicMock()

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.agents.runtime.loader.load_graph_config_data",
               new_callable=AsyncMock, side_effect=AssertionError("live load must not happen")) as mock_load, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=mock_graph), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):

        mock_run_test.return_value = {
            "actual_answer": "a", "retrieved_contexts": [],
            "metrics": {"answer_correctness": 0.9}, "score": 0.9, "duration_ms": 10,
        }

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

        mock_load.assert_not_called()
        mock_run_test.assert_called_once()
        assert mock_run_test.call_args.kwargs["question"] == "Frozen question"
        assert mock_run_test.call_args.kwargs["expected_answer"] == "Frozen expected answer"
        result = mock_session.add.call_args.args[0]
        assert result.test_id == test_id
        assert mock_run.status == "completed"


async def test_run_evaluation_rejects_changed_test_snapshot():
    """A snapshot whose content no longer matches its queue-time hash must
    fail before graph execution rather than run an unverified test set."""
    mock_run = _mock_run_obj()
    mock_run.test_snapshot = [{
        "id": str(uuid.uuid4()),
        "test_set_id": str(uuid.uuid4()),
        "question": "Modified question",
        "expected_answer": "Modified answer",
        "assertions": {},
    }]
    mock_run.test_hash = "0" * 64
    mock_agent = _mock_agent_obj()
    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [])
    mock_session.execute = AsyncMock(side_effect=AssertionError("must not read live tests"))

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.agents.graph.builder.build_graph") as mock_build_graph, \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

    assert mock_run.status == "failed"
    assert mock_run.error_code == "test_snapshot_hash_mismatch"
    mock_build_graph.assert_not_called()
    mock_run_test.assert_not_called()


async def test_run_evaluation_judge_failure_records_judge_failed():
    """A scorer failure lands as status=judge_failed with no score and no
    passed flag - an infra outage must not read as quality-0 results."""
    from app.domains.evals.services.runner import EvalJudgeError

    mock_run = _mock_run_obj()
    mock_agent = _mock_agent_obj()
    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "Q?"
    mock_test.expected_answer = "A"

    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [mock_test])

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test",
               new_callable=AsyncMock, side_effect=EvalJudgeError("answer_correctness")), \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

        result_arg = mock_session.add.call_args.args[0]
        assert result_arg.status == "judge_failed"
        assert result_arg.score is None
        assert result_arg.passed is None
        assert "judge metric failed" in result_arg.error
        assert mock_run.status == "completed"


async def test_run_evaluation_checks_assertions_when_judge_fails():
    from app.domains.evals.services.runner import EvalJudgeError, hash_eval_test_snapshot

    mock_run = _mock_run_obj()
    mock_test_id = uuid.uuid4()
    mock_run.test_snapshot = [{
        "id": str(mock_test_id),
        "test_set_id": str(uuid.uuid4()),
        "question": "Question",
        "expected_answer": "Expected",
        "assertions": {"output": {"must_contain": ["policy reference"]}},
    }]
    mock_run.test_hash = hash_eval_test_snapshot(mock_run.test_snapshot)
    mock_agent = _mock_agent_obj()
    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [])
    partial = {
        "actual_answer": "Generated without the required citation phrase.",
        "retrieved_contexts": [], "tool_calls": [], "sources": [],
        "metrics": {}, "details": {}, "score": None, "duration_ms": 12,
    }

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test",
               new_callable=AsyncMock,
               side_effect=EvalJudgeError("answer_correctness", partial_result=partial)), \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

    result = mock_session.add.call_args.args[0]
    assert result.status == "judge_failed"
    assert result.actual_answer == partial["actual_answer"]
    assert result.metrics["assert_output"] == 0.0
    assert result.metric_passes["assert_output"] is False
    assert result.score is None
    assert result.passed is None


async def test_run_evaluation_dependency_failure_records_dependency_failed():
    """A provider outage during generation maps to status=dependency_failed
    with the public error code, distinct from an answer-quality failure."""

    class RateLimitError(Exception):
        pass

    mock_run = _mock_run_obj()
    mock_agent = _mock_agent_obj()
    mock_test = MagicMock()
    mock_test.id = uuid.uuid4()
    mock_test.question = "Q?"
    mock_test.expected_answer = "A"

    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [mock_test])

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test",
               new_callable=AsyncMock, side_effect=RateLimitError("429")), \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

        result_arg = mock_session.add.call_args.args[0]
        assert result_arg.status == "dependency_failed"
        assert result_arg.error == "provider_unavailable"
        assert result_arg.score is None


async def test_run_evaluation_skips_tests_with_existing_results():
    """Idempotent retry: a test that already has an AgentEvalResult row for
    this run is not re-executed (the (run_id, test_id) unique constraint is
    the backstop; the pre-scan avoids the duplicate work)."""
    mock_run = _mock_run_obj()
    mock_agent = _mock_agent_obj()
    done_test = MagicMock()
    done_test.id = uuid.uuid4()
    pending_test = MagicMock()
    pending_test.id = uuid.uuid4()
    pending_test.question = "Q?"
    pending_test.expected_answer = "A"

    mock_session, mock_sf = _mock_session_for_run(
        mock_run, mock_agent, [done_test, pending_test], done_ids=[done_test.id]
    )

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.agents.graph.builder.build_graph", return_value=MagicMock()), \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):

        mock_run_test.return_value = {
            "actual_answer": "a", "retrieved_contexts": [],
            "metrics": {"answer_correctness": 0.9}, "score": 0.9, "duration_ms": 10,
        }

        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

        mock_run_test.assert_called_once()
        assert mock_run_test.call_args.kwargs["question"] == "Q?"


def test_advance_schedule_months_clamps_to_month_end():
    """Jan 31 + 1 month must land on Feb 28/29, not Mar 3."""
    from datetime import datetime, timezone

    from app.domains.evals.tasks import _advance_schedule

    base = datetime(2026, 1, 31, 9, 0, tzinfo=timezone.utc)
    assert _advance_schedule(base, "months", 1) == datetime(2026, 2, 28, 9, 0, tzinfo=timezone.utc)
    leap = datetime(2024, 1, 31, 9, 0, tzinfo=timezone.utc)
    assert _advance_schedule(leap, "months", 1) == datetime(2024, 2, 29, 9, 0, tzinfo=timezone.utc)


def test_advance_schedule_years_clamps_leap_day():
    from datetime import datetime, timezone

    from app.domains.evals.tasks import _advance_schedule

    base = datetime(2024, 2, 29, 9, 0, tzinfo=timezone.utc)
    assert _advance_schedule(base, "years", 1) == datetime(2025, 2, 28, 9, 0, tzinfo=timezone.utc)


def test_advance_schedule_simple_frequencies():
    from datetime import datetime, timedelta, timezone

    from app.domains.evals.tasks import _advance_schedule

    base = datetime(2026, 3, 15, 9, 0, tzinfo=timezone.utc)
    assert _advance_schedule(base, "minutes", 30) == base + timedelta(minutes=30)
    assert _advance_schedule(base, "hours", 2) == base + timedelta(hours=2)
    assert _advance_schedule(base, "days", 7) == base + timedelta(days=7)
    assert _advance_schedule(base, "weeks", 2) == base + timedelta(weeks=2)


async def test_deterministic_output_assertions_check_text_and_regex():
    from app.domains.evals.services.assertions import evaluate_deterministic_assertions

    metrics, details = evaluate_deterministic_assertions(
        {
            "output": {
                "exact": "Paid leave lasts 30 days.",
                "must_contain": ["paid"],
                "must_not_contain": ["denied"],
                "regex": [r"30 days"],
            }
        },
        answer="Paid leave lasts 30 days.",
        tool_calls=[],
        sources=[],
    )

    assert metrics == {"assert_output": 1.0}
    assert all(check["passed"] for check in details["assert_output"])
    assert any(
        check["code"] == "forbidden_text_absent" and check["expected"] == "denied"
        for check in details["assert_output"]
    )


async def test_deterministic_tool_source_and_citation_assertions():
    from app.domains.evals.services.assertions import evaluate_deterministic_assertions

    source_ok = str(uuid.uuid4())
    source_forbidden = str(uuid.uuid4())
    metrics, details = evaluate_deterministic_assertions(
        {
            "tools": {
                "required": ["retrieve"],
                "forbidden": ["create_jira_ticket"],
                "arguments": {"retrieve": {"required_keys": ["query"], "equals": {"query": "policy"}}},
            },
            "sources": {
                "allowed_document_ids": [source_ok],
                "required_document_ids": [source_ok],
                "forbidden_document_ids": [source_forbidden],
                "require_citations": True,
            },
        },
        answer="Policy details [1]. Orphan citation [4].",
        tool_calls=[
            {"name": "retrieve", "args": {"query": "policy"}},
            {"name": "create_jira_ticket", "args": {"summary": "unexpected"}},
        ],
        sources=[
            {"id": source_ok, "rank": 1},
            {"id": source_forbidden, "rank": 2},
        ],
    )

    assert metrics["assert_tools"] == 0.0
    assert metrics["assert_sources"] == 0.0
    assert metrics["assert_citations"] == 0.0
    assert metrics["assert_source_acl"] == 0.0
    assert any(c["code"] == "forbidden_tool_called" for c in details["assert_tools"])
    assert any(c["code"] == "unresolved_citation" for c in details["assert_citations"])


async def test_deterministic_failure_blocks_a_test_without_changing_ragas_score():
    from app.domains.evals.services.runner import hash_eval_test_snapshot

    mock_run = _mock_run_obj()
    mock_test_id = uuid.uuid4()
    mock_run.test_snapshot = [{
        "id": str(mock_test_id),
        "test_set_id": str(uuid.uuid4()),
        "question": "Q?",
        "expected_answer": "The answer",
        "assertions": {
            "output": {"must_contain": ["required phrase"]},
            "sources": {"require_citations": True},
        },
    }]
    mock_run.test_hash = hash_eval_test_snapshot(mock_run.test_snapshot)
    mock_run.thresholds = {
        "answer_correctness": 0.5,
        "assert_output": 0.0,
        "assert_sources": 0.0,
    }
    mock_agent = _mock_agent_obj()
    mock_session, mock_sf = _mock_session_for_run(mock_run, mock_agent, [])
    mock_graph = MagicMock()

    with patch("app.db.celery_session.get_celery_session_factory", return_value=mock_sf), \
         patch("app.domains.agents.graph.builder.build_graph", return_value=mock_graph), \
         patch("app.domains.evals.tasks.run_single_test", new_callable=AsyncMock) as mock_run_test, \
         patch("app.domains.evals.tasks.resolve_eval_judge_model", new_callable=AsyncMock, return_value="judge"):
        mock_run_test.return_value = {
            "actual_answer": "A good semantic response without the required words.",
            "retrieved_contexts": [],
            "tool_calls": [],
            "sources": [],
            "metrics": {"answer_correctness": 0.9, "answer_relevancy": 0.8},
            "details": {},
            "score": 0.85,
            "duration_ms": 10,
        }
        from app.domains.evals.tasks import _run_evaluation
        await _run_evaluation(str(mock_run.id), None)

    result = mock_session.add.call_args.args[0]
    assert result.metrics["assert_output"] == 0.0
    assert result.metrics["assert_sources"] == 0.0
    assert result.metric_passes["assert_output"] is False
    assert result.passed is False
    assert result.score == 0.85
