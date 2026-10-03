"""Tests for agent evaluation API."""

import uuid
from unittest.mock import patch

import pytest

from app.models import AgentEvalRun, AgentEvalTestSet, AgentSettings

pytestmark = pytest.mark.asyncio


async def _seed_agent(session_factory, slug="hr"):
    async with session_factory() as session:
        agent = AgentSettings(slug=slug, name="HR")
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        return agent


async def _seed_test_set(session_factory, agent, name="Set 1"):
    async with session_factory() as session:
        ts = AgentEvalTestSet(agent_id=agent.id, name=name, created_by="admin@example.com")
        session.add(ts)
        await session.commit()
        await session.refresh(ts)
        return ts


async def test_list_eval_test_sets_admin_only(client, auth_headers):
    res = await client.get("/api/admin/agents/hr/eval-test-sets", headers=auth_headers)
    assert res.status_code == 403


async def test_list_eval_test_sets(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.get("/api/admin/agents/hr/eval-test-sets", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_create_eval_test_set(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.post(
        "/api/admin/agents/hr/eval-test-sets",
        headers=admin_headers,
        json={"name": "Onboarding Tests", "description": "Basic onboarding Q&A"},
    )
    assert res.status_code == 201
    assert res.json()["name"] == "Onboarding Tests"
    assert res.json()["created_by"] == "admin@example.com"


async def test_create_eval_test_in_set(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    res = await client.post(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests",
        headers=admin_headers,
        json={
            "question": "What is PTO?",
            "expected_answer": "Paid time off",
            "assertions": {
                "output": {"must_contain": ["paid time off"]},
                "tools": {"forbidden": ["create_jira_ticket"]},
                "sources": {"require_citations": True},
            },
        },
    )
    assert res.status_code == 201
    assert res.json()["question"] == "What is PTO?"
    assert res.json()["assertions"]["output"]["must_contain"] == ["paid time off"]
    assert res.json()["assertions"]["tools"]["forbidden"] == ["create_jira_ticket"]


async def test_create_eval_test_rejects_invalid_assertions(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    test_set = await _seed_test_set(session_factory, agent)
    bad_assertions = [
        {"output": {"regex": ["("]}},
        {"output": {"json_schema": {"type": "object"}}},
    ]

    for assertions in bad_assertions:
        response = await client.post(
            f"/api/admin/agents/hr/eval-test-sets/{test_set.id}/tests",
            headers=admin_headers,
            json={"question": "Question", "expected_answer": "Answer", "assertions": assertions},
        )
        assert response.status_code == 422


async def test_update_eval_test_set(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    res = await client.put(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}",
        headers=admin_headers,
        json={"name": "Updated Name"},
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Updated Name"


async def test_delete_eval_test_set(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    res = await client.delete(f"/api/admin/agents/hr/eval-test-sets/{ts.id}", headers=admin_headers)
    assert res.status_code == 204


async def test_list_eval_runs(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.get("/api/admin/agents/hr/eval-runs", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_create_eval_run(client, admin_headers, session_factory, monkeypatch):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)

    def fake_delay(*args, **kwargs):
        pass
    monkeypatch.setattr("app.domains.evals.tasks.execute_eval_run.delay", fake_delay)

    res = await client.post(
        "/api/admin/agents/hr/eval-runs",
        headers=admin_headers,
        json={"name": "Run 1", "test_set_ids": [str(ts.id)]},
    )
    assert res.status_code == 201
    assert res.json()["status"] == "pending"


async def test_eval_run_keeps_queued_test_cases_after_edit_and_delete(
    client, admin_headers, session_factory, monkeypatch,
):
    from app.domains.evals.services.runner import hash_eval_test_snapshot
    from app.models import AgentEvalResult, AgentEvalTest

    agent = await _seed_agent(session_factory)
    test_set = await _seed_test_set(session_factory, agent)
    async with session_factory() as session:
        test = AgentEvalTest(
            test_set_id=test_set.id,
            question="Original question",
            expected_answer="Original expected answer",
            assertions={"output": {"must_contain": ["original token"]}},
        )
        session.add(test)
        await session.commit()
        await session.refresh(test)
        test_id = test.id

    monkeypatch.setattr("app.domains.evals.tasks.execute_eval_run.delay", lambda *a, **kw: None)
    response = await client.post(
        "/api/admin/agents/hr/eval-runs",
        headers=admin_headers,
        json={"name": "Frozen test run", "test_set_ids": [str(test_set.id)]},
    )
    assert response.status_code == 201
    run_id = uuid.UUID(response.json()["id"])
    test_hash = response.json()["test_hash"]
    assert len(test_hash) == 64

    async with session_factory() as session:
        run = await session.get(AgentEvalRun, run_id)
        assert run.test_snapshot == [{
            "id": str(test_id),
            "test_set_id": str(test_set.id),
            "question": "Original question",
            "expected_answer": "Original expected answer",
            "assertions": {"output": {"must_contain": ["original token"]}},
        }]
        assert run.test_hash == test_hash == hash_eval_test_snapshot(run.test_snapshot)

        live_test = await session.get(AgentEvalTest, test_id)
        live_test.question = "Edited question"
        live_test.expected_answer = "Edited expected answer"
        live_test.assertions = {"tools": {"forbidden": ["retrieve"]}}
        await session.commit()
        await session.delete(live_test)
        await session.commit()

        session.add(AgentEvalResult(
            run_id=run_id,
            test_id=test_id,
            actual_answer="Actual response",
            score=0.8,
            passed=True,
        ))
        await session.commit()

    detail = await client.get(
        f"/api/admin/agents/hr/eval-runs/{run_id}", headers=admin_headers
    )
    assert detail.status_code == 200
    assert detail.json()["test_hash"] == test_hash
    result = detail.json()["results"][0]
    assert result["question"] == "Original question"
    assert result["expected_answer"] == "Original expected answer"


async def test_create_eval_run_is_rate_limited(client, admin_headers, session_factory, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_expensive", "2/minute")
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)

    def fake_delay(*args, **kwargs):
        pass
    monkeypatch.setattr("app.domains.evals.tasks.execute_eval_run.delay", fake_delay)

    for i in range(2):
        res = await client.post(
            "/api/admin/agents/hr/eval-runs",
            headers=admin_headers,
            json={"name": f"Run {i}", "test_set_ids": [str(ts.id)]},
        )
        assert res.status_code == 201

    res = await client.post(
        "/api/admin/agents/hr/eval-runs",
        headers=admin_headers,
        json={"name": "Run 3", "test_set_ids": [str(ts.id)]},
    )
    assert res.status_code == 429


async def test_get_eval_run_detail(client, admin_headers, session_factory, monkeypatch):
    agent = await _seed_agent(session_factory)
    async with session_factory() as session:
        run = AgentEvalRun(agent_id=agent.id, name="Run 1", status="completed", thresholds={}, created_by="admin@example.com")
        session.add(run)
        await session.commit()
        await session.refresh(run)
    res = await client.get(f"/api/admin/agents/hr/eval-runs/{run.id}", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["name"] == "Run 1"
    assert res.json()["results"] == []


async def test_get_nonexistent_run(client, admin_headers):
    res = await client.get(f"/api/admin/agents/hr/eval-runs/{uuid.uuid4()}", headers=admin_headers)
    assert res.status_code == 404


async def _seed_run_with_result(session_factory, agent, *, trace_url=None):
    from app.models import AgentEvalResult, AgentEvalTest

    async with session_factory() as session:
        test_set = AgentEvalTestSet(agent_id=agent.id, name="Set", created_by="admin@example.com")
        session.add(test_set)
        await session.flush()
        test = AgentEvalTest(test_set_id=test_set.id, question="q", expected_answer="a")
        session.add(test)
        await session.flush()
        run = AgentEvalRun(agent_id=agent.id, name="Run 1", status="completed", thresholds={}, created_by="admin@example.com")
        session.add(run)
        await session.flush()
        result = AgentEvalResult(run_id=run.id, test_id=test.id, trace_url=trace_url)
        session.add(result)
        await session.commit()
        await session.refresh(run)
        await session.refresh(result)
        return run, result


async def test_get_eval_result_trace_admin_only(client, auth_headers):
    res = await client.get(
        f"/api/admin/agents/hr/eval-runs/{uuid.uuid4()}/results/{uuid.uuid4()}/trace",
        headers=auth_headers,
    )
    assert res.status_code == 403


async def test_get_eval_result_trace_unknown_run(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    _, result = await _seed_run_with_result(session_factory, agent, trace_url="http://localhost:3000/trace/abc123")

    res = await client.get(
        f"/api/admin/agents/hr/eval-runs/{uuid.uuid4()}/results/{result.id}/trace",
        headers=admin_headers,
    )
    assert res.status_code == 404


async def test_get_eval_result_trace_no_trace_url(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    run, result = await _seed_run_with_result(session_factory, agent, trace_url=None)

    res = await client.get(
        f"/api/admin/agents/hr/eval-runs/{run.id}/results/{result.id}/trace",
        headers=admin_headers,
    )
    assert res.status_code == 404


async def test_get_eval_result_trace_result_belongs_to_different_run(
    client, admin_headers, session_factory,
):
    agent = await _seed_agent(session_factory)
    _, result = await _seed_run_with_result(session_factory, agent, trace_url="http://localhost:3000/trace/abc123")
    other_run, _ = await _seed_run_with_result(session_factory, agent, trace_url=None)

    res = await client.get(
        f"/api/admin/agents/hr/eval-runs/{other_run.id}/results/{result.id}/trace",
        headers=admin_headers,
    )
    assert res.status_code == 404


async def test_get_eval_result_trace_happy_path(client, admin_headers, session_factory):
    from datetime import UTC, datetime

    from app.domains.usage.schemas import TraceDetailOut

    agent = await _seed_agent(session_factory)
    run, result = await _seed_run_with_result(
        session_factory, agent, trace_url="http://localhost:3000/trace/abc123",
    )

    fake_detail = TraceDetailOut(
        id="abc123", name="eval run", timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        latency=1.0, total_cost=0.01, input=None, output=None, observations=[],
    )
    with patch("app.domains.evals.routers.evals.get_trace_detail", return_value=fake_detail) as mock_get:
        res = await client.get(
            f"/api/admin/agents/hr/eval-runs/{run.id}/results/{result.id}/trace",
            headers=admin_headers,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["id"] == "abc123"
    assert body["agent_id"] == "hr"
    assert mock_get.call_args[0][0] == "abc123"


# ---------------------------------------------------------------------------
# test-set / test not-found branches
# ---------------------------------------------------------------------------


async def test_update_eval_test_set_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.put(
        f"/api/admin/agents/hr/eval-test-sets/{uuid.uuid4()}", headers=admin_headers, json={"name": "X"}
    )
    assert res.status_code == 404


async def test_delete_eval_test_set_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.delete(f"/api/admin/agents/hr/eval-test-sets/{uuid.uuid4()}", headers=admin_headers)
    assert res.status_code == 404


async def test_create_eval_test_test_set_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.post(
        f"/api/admin/agents/hr/eval-test-sets/{uuid.uuid4()}/tests",
        headers=admin_headers,
        json={"question": "Q", "expected_answer": "A"},
    )
    assert res.status_code == 404


async def test_update_eval_test(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    create_res = await client.post(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests",
        headers=admin_headers,
        json={"question": "Q1", "expected_answer": "A1"},
    )
    test_id = create_res.json()["id"]

    res = await client.put(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests/{test_id}",
        headers=admin_headers,
        json={
            "question": "Q1 updated",
            "assertions": {"output": {"must_contain": ["updated phrase"]}},
        },
    )
    assert res.status_code == 200
    assert res.json()["question"] == "Q1 updated"
    assert res.json()["assertions"]["output"]["must_contain"] == ["updated phrase"]


async def test_update_eval_test_wrong_test_set_not_found(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts1 = await _seed_test_set(session_factory, agent, name="Set 1")
    ts2 = await _seed_test_set(session_factory, agent, name="Set 2")
    create_res = await client.post(
        f"/api/admin/agents/hr/eval-test-sets/{ts1.id}/tests",
        headers=admin_headers,
        json={"question": "Q1", "expected_answer": "A1"},
    )
    test_id = create_res.json()["id"]

    res = await client.put(
        f"/api/admin/agents/hr/eval-test-sets/{ts2.id}/tests/{test_id}",
        headers=admin_headers,
        json={"question": "nope"},
    )
    assert res.status_code == 404


async def test_delete_eval_test(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    create_res = await client.post(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests",
        headers=admin_headers,
        json={"question": "Q1", "expected_answer": "A1"},
    )
    test_id = create_res.json()["id"]

    res = await client.delete(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests/{test_id}", headers=admin_headers
    )
    assert res.status_code == 204


async def test_delete_eval_test_not_found(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)
    res = await client.delete(
        f"/api/admin/agents/hr/eval-test-sets/{ts.id}/tests/{uuid.uuid4()}", headers=admin_headers
    )
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# eval-runs: invalid test set ids, detail with results, delete
# ---------------------------------------------------------------------------


async def test_create_eval_run_invalid_test_set_ids(client, admin_headers, session_factory, monkeypatch):
    await _seed_agent(session_factory)

    def fake_delay(*_args, **_kwargs):
        pass
    monkeypatch.setattr("app.domains.evals.tasks.execute_eval_run.delay", fake_delay)

    res = await client.post(
        "/api/admin/agents/hr/eval-runs",
        headers=admin_headers,
        json={"name": "Run 1", "test_set_ids": [str(uuid.uuid4())]},
    )
    assert res.status_code == 400


async def test_get_eval_run_detail_with_results(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    run, _result = await _seed_run_with_result(session_factory, agent, trace_url="http://localhost:3000/trace/xyz")

    res = await client.get(f"/api/admin/agents/hr/eval-runs/{run.id}", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total_tests"] == 1
    assert len(body["results"]) == 1
    assert body["results"][0]["test_name"] == "q"


async def test_delete_eval_run(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    async with session_factory() as session:
        run = AgentEvalRun(agent_id=agent.id, name="Run 1", status="completed", thresholds={}, created_by="admin@example.com")
        session.add(run)
        await session.commit()
        await session.refresh(run)

    res = await client.delete(f"/api/admin/agents/hr/eval-runs/{run.id}", headers=admin_headers)
    assert res.status_code == 204


async def test_delete_eval_run_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.delete(f"/api/admin/agents/hr/eval-runs/{uuid.uuid4()}", headers=admin_headers)
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# eval-schedules
# ---------------------------------------------------------------------------


async def test_list_eval_schedules_admin_only(client, auth_headers):
    res = await client.get("/api/admin/agents/hr/eval-schedules", headers=auth_headers)
    assert res.status_code == 403


async def test_list_eval_schedules_empty(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.get("/api/admin/agents/hr/eval-schedules", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_create_eval_schedule(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    ts = await _seed_test_set(session_factory, agent)

    res = await client.post(
        "/api/admin/agents/hr/eval-schedules",
        headers=admin_headers,
        json={
            "name": "Weekly",
            "frequency": "weekly",
            "interval": 1,
            "start_date": "2026-01-01T00:00:00Z",
            "test_set_ids": [str(ts.id)],
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "Weekly"
    assert body["enabled"] is True


async def test_create_eval_schedule_invalid_test_set_ids(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.post(
        "/api/admin/agents/hr/eval-schedules",
        headers=admin_headers,
        json={
            "name": "Weekly",
            "frequency": "weekly",
            "start_date": "2026-01-01T00:00:00Z",
            "test_set_ids": [str(uuid.uuid4())],
        },
    )
    assert res.status_code == 400


async def _seed_schedule(session_factory, agent, **kwargs):
    from datetime import UTC, datetime

    from app.models import AgentEvalSchedule

    async with session_factory() as session:
        schedule = AgentEvalSchedule(
            agent_id=agent.id,
            name=kwargs.pop("name", "Weekly"),
            frequency=kwargs.pop("frequency", "weekly"),
            interval=kwargs.pop("interval", 1),
            start_date=kwargs.pop("start_date", datetime(2026, 1, 1, tzinfo=UTC)),
            created_by="admin@example.com",
            **kwargs,
        )
        session.add(schedule)
        await session.commit()
        await session.refresh(schedule)
        return schedule


async def test_update_eval_schedule(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    schedule = await _seed_schedule(session_factory, agent)

    res = await client.put(
        f"/api/admin/agents/hr/eval-schedules/{schedule.id}",
        headers=admin_headers,
        json={"enabled": False, "name": "Renamed"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is False
    assert body["name"] == "Renamed"


async def test_update_eval_schedule_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.put(
        f"/api/admin/agents/hr/eval-schedules/{uuid.uuid4()}", headers=admin_headers, json={"enabled": False}
    )
    assert res.status_code == 404


async def test_delete_eval_schedule(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory)
    schedule = await _seed_schedule(session_factory, agent)

    res = await client.delete(f"/api/admin/agents/hr/eval-schedules/{schedule.id}", headers=admin_headers)
    assert res.status_code == 204


async def test_delete_eval_schedule_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory)
    res = await client.delete(f"/api/admin/agents/hr/eval-schedules/{uuid.uuid4()}", headers=admin_headers)
    assert res.status_code == 404
