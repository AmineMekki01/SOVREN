"""Execution-level tests for _execute_workflow -- the actual DAG engine,
as opposed to the CRUD router tested in test_agent_workflows.py."""

import pytest
from unittest.mock import AsyncMock, patch

from app.domains.agents.catalogue import DEFAULT_MODEL


def _spec(slug: str, tools=None):
    from app.domains.agents.graph import AgentSpec

    return AgentSpec(
        slug=slug, name=slug, description=f"{slug} test agent", system_prompt=f"You are {slug}.",
        default_model=DEFAULT_MODEL, tools=tools or [], is_orchestrator=False,
        is_router=False, routes_to=[], agent_type="standard", research_config=None,
    )


def _abnormal(step_trace):
    return [s for s in step_trace if s["status"] != "ok"]


@pytest.mark.asyncio
async def test_execute_workflow_runs_a_two_step_chain_and_renders_output():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": ["query"],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "out1",
             "inputs": [{"name": "query", "source": "input.query"}]},
            {"id": "step_2", "agent_slug": "b", "output_var": "out2",
             "inputs": [{"name": "context", "source": "step_1.out1"}]},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "step_2"}],
        "output": "{{step_2.out2}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}
    settings_map = {"a": {}, "b": {}}

    fake_final_state = {"response_text": "final answer"}
    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hello", registry, settings_map)

    assert result == "final answer"
    assert _abnormal(step_trace) == []
    assert {s["node_id"] for s in step_trace} == {"step_1", "step_2"}
    assert all(s["status"] == "ok" for s in step_trace)
    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert step_1["output"] == "final answer"
    assert "step_1" in step_1["prompt"] or step_1["prompt"]  # rendered prompt is present
    assert step_1["duration_ms"] >= 0
    assert mock_graph.ainvoke.call_count == 2
    first_call_state = mock_graph.ainvoke.call_args_list[0].args[0]
    assert first_call_state["forced_agent"] == "a"


@pytest.mark.asyncio
async def test_execute_workflow_runs_independent_nodes_in_parallel():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
            {"id": "c", "agent_slug": "c", "output_var": "out",
             "inputs": [{"name": "x", "source": "a.out"}, {"name": "y", "source": "b.out"}]},
        ],
        "edges": [{"id": "e1", "source": "a", "target": "c"}, {"id": "e2", "source": "b", "target": "c"}],
        "output": "{{c.out}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b"), "c": _spec("c")}
    settings_map = {"a": {}, "b": {}, "c": {}}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, settings_map)

    assert result == "done"
    assert _abnormal(step_trace) == []
    assert mock_graph.ainvoke.call_count == 3


@pytest.mark.asyncio
async def test_execute_workflow_raises_on_cycle():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [{"id": "a", "agent_slug": "a", "output_var": "out"}, {"id": "b", "agent_slug": "b", "output_var": "out"}],
        "edges": [{"id": "e1", "source": "a", "target": "b"}, {"id": "e2", "source": "b", "target": "a"}],
        "output": "",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}
    with pytest.raises(ValueError, match="cycle"):
        await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})


@pytest.mark.asyncio
async def test_workflow_step_invokes_sub_agent_with_forced_agent_and_no_persisted_checkpointer():
    """The core behavioral fix: a step must be invoked through a graph built
    with checkpointer=None (ephemeral, no cross-turn memory bleed) and
    workflows={} (no recursive workflow triggering), using forced_agent to
    reach the target agent's real node directly."""
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [{"id": "step_1", "agent_slug": "a", "output_var": "out"}],
        "edges": [], "output": "{{step_1.out}}",
    }
    registry = {"a": _spec("a")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "ok"}
        mock_build.return_value = mock_graph

        await _execute_workflow(workflow_def, "hi", registry, {"a": {}})

    mock_build.assert_called_once()
    _, kwargs = mock_build.call_args
    assert kwargs["checkpointer"] is None
    assert kwargs["workflows"] == {}


@pytest.mark.asyncio
async def test_unsatisfied_condition_skips_the_node_and_records_a_reason():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
        ],
        "edges": [{
            "id": "e1", "source": "a", "target": "b",
            "condition": {"output": "out", "operator": "contains", "value": "approved"},
        }],
        "output": "{{b.out}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})

    assert mock_graph.ainvoke.call_count == 1  # only "a" ran
    skipped = [s for s in step_trace if s["status"] == "skipped"]
    assert len(skipped) == 1
    assert skipped[0]["node_id"] == "b"
    assert "not met" in skipped[0]["reason"]
    assert skipped[0]["prompt"] is None
    assert skipped[0]["output"] is None


@pytest.mark.asyncio
async def test_satisfied_condition_runs_the_node():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
        ],
        "edges": [{
            "id": "e1", "source": "a", "target": "b",
            "condition": {"output": "out", "operator": "contains", "value": "approved"},
        }],
        "output": "{{b.out}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "approved by manager"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})

    assert mock_graph.ainvoke.call_count == 2  # both a and b ran
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_skip_cascades_to_a_node_only_reachable_through_a_skipped_node():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
            {"id": "c", "agent_slug": "c", "output_var": "out"},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "b", "condition": {"output": "out", "operator": "contains", "value": "approved"}},
            {"id": "e2", "source": "b", "target": "c"},
        ],
        "output": "",
    }
    registry = {"a": _spec("a"), "b": _spec("b"), "c": _spec("c")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}, "c": {}})

    assert mock_graph.ainvoke.call_count == 1  # only "a" ran
    skipped_ids = {s["node_id"] for s in step_trace if s["status"] == "skipped"}
    assert skipped_ids == {"b", "c"}
    c_skip = next(s for s in step_trace if s["node_id"] == "c")
    assert "was skipped" in c_skip["reason"]


@pytest.mark.asyncio
async def test_merge_node_runs_if_any_incoming_edge_is_satisfied():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
            {"id": "c", "agent_slug": "c", "output_var": "out"},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "c", "condition": {"output": "out", "operator": "contains", "value": "approved"}},
            {"id": "e2", "source": "b", "target": "c"},
        ],
        "output": "{{c.out}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b"), "c": _spec("c")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}, "c": {}})

    assert mock_graph.ainvoke.call_count == 3  # a, b, and c (reached via b) all ran
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_a_failing_step_is_isolated_and_recorded_without_killing_siblings():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
        ],
        "edges": [],
        "output": "",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}

    async def _ainvoke(state, config=None):
        if state["forced_agent"] == "a":
            raise RuntimeError("boom")
        return {"response_text": "b ran fine"}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.side_effect = _ainvoke
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})

    by_id = {s["node_id"]: s for s in step_trace}
    assert by_id["a"]["status"] == "failed"
    assert "boom" in by_id["a"]["reason"]
    assert by_id["a"]["output"] is None
    assert by_id["a"]["prompt"]  # prompt was still captured even though the step failed
    assert by_id["b"]["status"] == "ok"  # sibling in the same level was not cancelled
    assert by_id["b"]["output"] == "b ran fine"


@pytest.mark.asyncio
async def test_a_downstream_conditional_edge_from_a_failed_step_is_treated_as_unsatisfied():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["query"],
        "nodes": [
            {"id": "a", "agent_slug": "a", "output_var": "out"},
            {"id": "b", "agent_slug": "b", "output_var": "out"},
        ],
        "edges": [{
            "id": "e1", "source": "a", "target": "b",
            "condition": {"output": "out", "operator": "contains", "value": "approved"},
        }],
        "output": "",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.side_effect = RuntimeError("boom")
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})

    by_id = {s["node_id"]: s for s in step_trace}
    assert by_id["a"]["status"] == "failed"
    assert by_id["b"]["status"] == "skipped"  # never got a value from "a", so the condition can't be satisfied


@pytest.mark.asyncio
async def test_input_values_seed_variables_directly_when_provided():
    from app.domains.agents.graph import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": ["topic", "tone"],
        "nodes": [{"id": "step_1", "agent_slug": "a", "output_var": "out",
                   "inputs": [{"name": "topic", "source": "input.topic"}, {"name": "tone", "source": "input.tone"}]}],
        "edges": [], "output": "{{step_1.out}}",
    }
    registry = {"a": _spec("a")}

    with patch("app.domains.agents.graph.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        result, step_trace = await _execute_workflow(
            workflow_def, "", registry, {"a": {}}, input_values={"topic": "onboarding", "tone": "friendly"},
        )

    assert "onboarding" in step_trace[0]["prompt"]
    assert "friendly" in step_trace[0]["prompt"]


@pytest.mark.asyncio
async def test_persist_workflow_run_result_updates_the_row(monkeypatch, session_factory):
    from app.domains.agents.graph import _persist_workflow_run_result
    from app.models import AgentSettings, AgentWorkflow

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-run-agent", name="Agent", agent_type="standard"))
        session.add(AgentWorkflow(owner_agent_slug="wf-run-agent", enabled=True, is_published=True))
        await session.commit()

    await _persist_workflow_run_result(
        "wf-run-agent", [{"node_id": "b", "label": "Step B", "reason": "condition not met"}],
    )

    async with session_factory() as session:
        from sqlalchemy import select
        row = await session.scalar(select(AgentWorkflow).where(AgentWorkflow.owner_agent_slug == "wf-run-agent"))
        assert row.last_run_at is not None
        assert row.last_run_skipped_steps == [{"node_id": "b", "label": "Step B", "reason": "condition not met"}]


@pytest.mark.asyncio
async def test_persist_workflow_run_result_is_a_noop_when_no_workflow_row_exists(monkeypatch, session_factory):
    from app.domains.agents.graph import _persist_workflow_run_result

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    # Should not raise even though no AgentWorkflow row exists for this slug.
    await _persist_workflow_run_result("does-not-exist-agent", [])
