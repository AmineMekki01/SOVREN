"""Execution-level tests for _execute_workflow -- the actual DAG engine,
as opposed to the CRUD router tested in test_agent_workflows.py."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
from app.domains.agents.workflows import engine as workflows_module


def _spec(slug: str, tools=None):
    from app.domains.agents.graph.builder import AgentSpec

    return AgentSpec(
        slug=slug, name=slug, description=f"{slug} test agent", system_prompt=f"You are {slug}.",
        default_model=DEFAULT_MODEL, tools=tools or [], is_orchestrator=False,
        is_router=False, routes_to=[], agent_type="standard", research_config=None,
    )


def _abnormal(step_trace):
    return [s for s in step_trace if s["status"] != "ok"]


@pytest.mark.asyncio
async def test_execute_workflow_runs_a_catalog_tool_node_with_mapped_input():
    from app.domains.agents.workflows.engine import _execute_workflow

    fake_tool = MagicMock()
    fake_tool.description = "Look up information."
    fake_tool.ainvoke = AsyncMock(return_value='{"answer": "ok"}')
    fake_tool.model_copy.return_value = fake_tool
    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "query"}]}},
            {"id": "step_1", "type": "tool", "tool_slug": "lookup", "output_var": "answer",
             "inputs": [{"name": "query", "source": "input.query"}],
             "outputs": [{"name": "answer", "path": "answer"}]},
            {"id": "output", "type": "output", "output_config": {"source": "step_1.answer"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "step_1"},
            {"id": "e2", "source": "step_1", "target": "output"},
        ],
    }
    registry = {"a": _spec("a")}
    settings_map = {
        "a": {
            "tool_definitions": {"lookup": {"handler_key": "web_search", "description": "Look up information."}},
        },
    }

    with patch.dict("app.domains.agents.tools.registry.TOOL_REGISTRY", {"web_search": fake_tool}):
        result = await _execute_workflow(workflow_def, "hello", registry, settings_map)

    assert result.output == "ok"
    fake_tool.ainvoke.assert_awaited_once_with({"query": "hello"})


@pytest.mark.asyncio
async def test_tool_node_accepts_literal_and_template_input_values():
    from app.domains.agents.workflows.engine import _execute_workflow

    fake_tool = MagicMock()
    fake_tool.description = "Send email."
    fake_tool.ainvoke = AsyncMock(return_value='{"sent": true}')
    fake_tool.model_copy.return_value = fake_tool
    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "query"}]}},
            {"id": "step_1", "type": "tool", "tool_slug": "send_email", "output_var": "sent",
             "inputs": [
                 {"name": "to", "source": "ops@acme.com"},
                 {"name": "subject", "source": "Report: {{input.query}}"},
                 {"name": "body", "source": "input.query"},
             ],
             "outputs": [{"name": "sent", "path": "sent"}]},
            {"id": "output", "type": "output", "output_config": {"source": "step_1.sent"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "step_1"},
            {"id": "e2", "source": "step_1", "target": "output"},
        ],
    }
    registry = {"a": _spec("a")}
    settings_map = {
        "a": {
            "tool_definitions": {
                "send_email": {
                    "handler_key": "send_email",
                    "input_schema": {"properties": {"to": {}, "subject": {}, "body": {}}},
                }
            },
        },
    }

    with patch.dict("app.domains.agents.tools.registry.TOOL_REGISTRY", {"send_email": fake_tool}):
        result = await _execute_workflow(workflow_def, "hello", registry, settings_map)

    fake_tool.ainvoke.assert_awaited_once_with({
        "to": "ops@acme.com",
        "subject": "Report: hello",
        "body": "hello",
    })
    assert "true" in result.output or result.output


@pytest.mark.asyncio
async def test_execute_workflow_runs_a_two_step_chain_and_renders_output():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [{"name": "query"}],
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
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "final answer"
    assert _abnormal(step_trace) == []
    assert {s["node_id"] for s in step_trace} == {"input", "step_1", "step_2", "output"}
    assert all(s["status"] == "ok" for s in step_trace)
    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert step_1["output"] == "final answer"
    assert "step_1" in step_1["prompt"] or step_1["prompt"]  # rendered prompt is present
    assert step_1["duration_ms"] >= 0
    assert mock_graph.ainvoke.call_count == 2


@pytest.mark.asyncio
async def test_execute_workflow_passes_user_id_and_conversation_id_into_agent_steps():
    """Regression: an agent-type workflow step reuses make_agent_node via a
    nested graph invocation, which already calls record_usage -- but that
    call was a silent no-op, because the nested step_graph.ainvoke(...)
    input state never carried user_id/conversation_id (record_usage returns
    immediately when user_id is None). Verify they now flow through from
    the turn's execution context."""
    from app.core.execution_context import (
        ExecutionContext, reset_execution_context, set_execution_context,
    )
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "step_1", "agent_slug": "a", "output_var": "out1"},
            {"id": "output", "type": "output", "output_config": {"source": "step_1.out1"}},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "output"}],
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    fake_final_state = {"response_text": "final answer"}
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph

        token = set_execution_context(ExecutionContext(user_id="user-1", conversation_id="conv-1", agent_slug="a"))
        try:
            await _execute_workflow(workflow_def, "hello", registry, settings_map)
        finally:
            reset_execution_context(token)

    invoke_input_state = mock_graph.ainvoke.call_args.args[0]
    assert invoke_input_state["user_id"] == "user-1"
    assert invoke_input_state["conversation_id"] == "conv-1"


@pytest.mark.asyncio
async def test_input_steps_trace_shows_the_seeded_values_not_a_blank():
    """Regression: the Input node's own step_values was always {} (it's a
    no-op marker -- the real seeding happens once, before the loop, into
    variables["input"]), and the main loop unconditionally did
    variables[sid] = step_values for every node, clobbering the real seed
    with {} right after the Input node's own trace entry was built. The
    trace's "input" step showed a blank output with no way to see what was
    actually passed in."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "employee_id", "description": ""}]}},
            {"id": "step_1", "agent_slug": "x", "output_var": "out",
             "inputs": [{"name": "employee_id", "source": "input.employee_id"}]},
        ],
        "edges": [],
        "output": "{{step_1.out}}",
    }
    registry = {"x": _spec("x")}
    settings_map = {"x": {}}

    async def fake_ainvoke(state, **kwargs):
        return {"response_text": "done"}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke = fake_ainvoke
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map, input_values={"employee_id": "42"})
        _, step_trace = _exec_result.output, _exec_result.step_trace

    input_step = next(s for s in step_trace if s["node_id"] == "input")
    assert input_step["output"] == '{"employee_id": "42"}'


@pytest.mark.asyncio
async def test_input_reference_from_a_later_level_node_still_resolves():
    """Test that input references from later level nodes still resolve"""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "employee_id", "description": ""}]}},
            {"id": "step_1", "agent_slug": "x", "output_var": "out"},
            {"id": "step_2", "agent_slug": "y", "output_var": "out",
             "inputs": [{"name": "employee_id", "source": "input.employee_id"}]},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "step_2"}],
        "output": "{{step_2.out}}",
    }
    registry = {"x": _spec("x"), "y": _spec("y")}
    settings_map = {"x": {}, "y": {}}
    seen_prompts: list[str] = []

    async def fake_ainvoke(state, **kwargs):
        prompt = state["messages"][0].content
        if state["forced_agent"] == "y":
            seen_prompts.append(prompt)
        return {"response_text": "done"}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke = fake_ainvoke
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map, input_values={"employee_id": "42"})
        _, step_trace = _exec_result.output, _exec_result.step_trace

    assert "42" in seen_prompts[0]
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_instructions_field_renders_variable_placeholders():
    """Test that instructions field renders variable placeholders"""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [{"name": "query"}],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "out1",
             "inputs": [{"name": "query", "source": "input.query"}]},
            {"id": "step_2", "agent_slug": "b", "output_var": "out2",
             "instructions": "The upstream result was {{step_1.out1}}. Now respond."},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "step_2"}],
        "output": "{{step_2.out2}}",
    }
    registry = {"a": _spec("a"), "b": _spec("b")}
    settings_map = {"a": {}, "b": {}}

    fake_final_state = {"response_text": "final answer"}
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        _, step_trace = _exec_result.output, _exec_result.step_trace

    step_2 = next(s for s in step_trace if s["node_id"] == "step_2")
    assert "{{step_1.out1}}" not in step_2["prompt"]
    assert "The upstream result was final answer." in step_2["prompt"]


@pytest.mark.asyncio
async def test_step_trace_output_is_always_a_string_even_for_numeric_step_outputs():
    """Regression: WorkflowStepTrace.output is typed `str | None`, but an
    HTTP or transform step's output_var can resolve to a raw JMESPath value
    (float, bool, ...). Before this fix, a numeric primary output (e.g. an
    HTTP step extracting a price) crashed the whole test-run endpoint with a
    500 at response-model validation, after every step had already run and
    been billed."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "price", "type": "transform", "output_var": "amount",
             "transform_config": {"outputs": [{"name": "amount", "path": "`139.93`"}]}},
        ],
        "edges": [],
        "output": "{{price.amount}}",
    }

    _exec_result = await _execute_workflow(workflow_def, "hello", {}, {})
    _, step_trace = _exec_result.output, _exec_result.step_trace

    price_step = next(s for s in step_trace if s["node_id"] == "price")
    assert price_step["status"] == "ok"
    assert price_step["output"] == "139.93"
    assert isinstance(price_step["output"], str)


@pytest.mark.asyncio
async def test_execute_workflow_runs_independent_nodes_in_parallel():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "done"
    assert _abnormal(step_trace) == []
    assert mock_graph.ainvoke.call_count == 3


@pytest.mark.asyncio
async def test_execute_workflow_raises_on_cycle():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
        "nodes": [{"id": "step_1", "agent_slug": "a", "output_var": "out"}],
        "edges": [], "output": "{{step_1.out}}",
    }
    registry = {"a": _spec("a")}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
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
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})
        step_trace = _exec_result.step_trace

    assert mock_graph.ainvoke.call_count == 1  # only "a" ran
    skipped_by_id = {s["node_id"]: s for s in step_trace if s["status"] == "skipped"}
    # "output" is only wired from leaf node "b" (see _synthesize_input_output_nodes),
    # so it cascades to skipped along with "b".
    assert set(skipped_by_id) == {"b", "output"}
    assert "not met" in skipped_by_id["b"]["reason"]
    assert skipped_by_id["b"]["prompt"] is None
    assert skipped_by_id["b"]["output"] is None


@pytest.mark.asyncio
async def test_satisfied_condition_runs_the_node():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "approved by manager"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})
        step_trace = _exec_result.step_trace

    assert mock_graph.ainvoke.call_count == 2  # both a and b ran
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_skip_cascades_to_a_node_only_reachable_through_a_skipped_node():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}, "c": {}})
        step_trace = _exec_result.step_trace

    assert mock_graph.ainvoke.call_count == 1  # only "a" ran
    skipped_ids = {s["node_id"] for s in step_trace if s["status"] == "skipped"}
    # "output" is only wired from leaf node "c" (see _synthesize_input_output_nodes),
    # so it cascades to skipped along with "c".
    assert skipped_ids == {"b", "c", "output"}
    c_skip = next(s for s in step_trace if s["node_id"] == "c")
    assert "was skipped" in c_skip["reason"]


@pytest.mark.asyncio
async def test_merge_node_runs_if_any_incoming_edge_is_satisfied():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "rejected"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}, "c": {}})
        step_trace = _exec_result.step_trace

    assert mock_graph.ainvoke.call_count == 3  # a, b, and c (reached via b) all ran
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_a_failing_step_is_isolated_and_recorded_without_killing_siblings():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.side_effect = _ainvoke
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})
        step_trace = _exec_result.step_trace

    by_id = {s["node_id"]: s for s in step_trace}
    assert by_id["a"]["status"] == "failed"
    assert "boom" in by_id["a"]["reason"]
    assert by_id["a"]["output"] is None
    assert by_id["a"]["prompt"]  # prompt was still captured even though the step failed
    assert by_id["b"]["status"] == "ok"  # sibling in the same level was not cancelled
    assert by_id["b"]["output"] == "b ran fine"


@pytest.mark.asyncio
async def test_a_downstream_conditional_edge_from_a_failed_step_is_treated_as_unsatisfied():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "query"}],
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

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.side_effect = RuntimeError("boom")
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, {"a": {}, "b": {}})
        step_trace = _exec_result.step_trace

    by_id = {s["node_id"]: s for s in step_trace}
    assert by_id["a"]["status"] == "failed"
    assert by_id["b"]["status"] == "skipped"  # never got a value from "a", so the condition can't be satisfied


@pytest.mark.asyncio
async def test_input_values_seed_variables_directly_when_provided():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "topic"}, {"name": "tone"}],
        "nodes": [{"id": "step_1", "agent_slug": "a", "output_var": "out",
                   "inputs": [{"name": "topic", "source": "input.topic"}, {"name": "tone", "source": "input.tone"}]}],
        "edges": [], "output": "{{step_1.out}}",
    }
    registry = {"a": _spec("a")}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(
            workflow_def, "", registry, {"a": {}}, input_values={"topic": "onboarding", "tone": "friendly"},
        )
        step_trace = _exec_result.step_trace

    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert "onboarding" in step_1["prompt"]
    assert "friendly" in step_1["prompt"]


class _FakeStreamResponse:
    def __init__(self, body: bytes):
        self.status_code = 200
        self._body = body
        self.encoding = "utf-8"
        self.headers = {"content-type": "application/json"}

    async def aiter_bytes(self):
        yield self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


def _mock_http_client(body: bytes):
    from unittest.mock import MagicMock

    mock_client = MagicMock()
    mock_client.stream = MagicMock(return_value=_FakeStreamResponse(body))
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    return mock_client


@pytest.mark.asyncio
async def test_execute_workflow_mixes_agent_http_and_transform_steps():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [{"name": "order_id"}],
        "nodes": [
            {"id": "fetch", "type": "http", "output_var": "status_text",
             "http_config": {
                     "method": "GET", "url": "https://api.example.com/orders/{{input.order_id}}",
                 "query_params": [], "headers": [], "body_type": "none", "body": None,
                 "auth": {"type": "none"}, "timeout_seconds": 30.0,
                 "outputs": [{"name": "status_text", "path": "status"}],
             }},
            {"id": "reshape", "type": "transform", "output_var": "summary",
             "transform_config": {"outputs": [{"name": "summary", "path": "fetch.status_text"}]}},
            {"id": "notify", "agent_slug": "notifier", "output_var": "out",
             "inputs": [{"name": "summary", "source": "reshape.summary"}]},
        ],
        "edges": [
            {"id": "e1", "source": "fetch", "target": "reshape"},
            {"id": "e2", "source": "reshape", "target": "notify"},
        ],
        "output": "{{notify.out}}",
    }
    registry = {"notifier": _spec("notifier")}
    settings_map = {"notifier": {}}

    mock_client = _mock_http_client(b'{"status": "shipped"}')

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client), \
         patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "Order shipped notification sent"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "", registry, settings_map, input_values={"order_id": "42"})
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "Order shipped notification sent"
    assert _abnormal(step_trace) == []
    fetch_trace = next(s for s in step_trace if s["node_id"] == "fetch")
    reshape_trace = next(s for s in step_trace if s["node_id"] == "reshape")
    assert fetch_trace["status"] == "ok"
    assert fetch_trace["http"]["host"] == "api.example.com"
    assert fetch_trace["http"]["method"] == "GET"
    assert fetch_trace["http"]["status"] == 200
    assert fetch_trace["http"]["size_bytes"] == len(b'{"status": "shipped"}')
    assert reshape_trace["status"] == "ok"


@pytest.mark.asyncio
async def test_execute_workflow_isolates_a_failing_http_step():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [],
        "nodes": [
            {"id": "bad_fetch", "type": "http", "output_var": "output",
             "http_config": {
                 "method": "GET", "url": "http://127.0.0.1/admin",
                 "query_params": [], "headers": [], "body_type": "none", "body": None,
                 "auth": {"type": "none"}, "timeout_seconds": 30.0, "outputs": [],
             }},
            {"id": "sibling", "agent_slug": "a", "output_var": "out"},
        ],
        "edges": [],
        "output": "{{sibling.out}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "sibling ran fine"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "sibling ran fine"
    bad = next(s for s in step_trace if s["node_id"] == "bad_fetch")
    assert bad["status"] == "failed"
    assert "HTTPS" in bad["reason"]
    sibling = next(s for s in step_trace if s["node_id"] == "sibling")
    assert sibling["status"] == "ok"


@pytest.mark.asyncio
async def test_execute_workflow_conditional_edge_from_an_http_step_output():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True, "input_schema": [],
        "nodes": [
            {"id": "fetch", "type": "http", "output_var": "status_text",
             "http_config": {
                 "method": "GET", "url": "http://93.184.216.34/status",
                 "query_params": [], "headers": [], "body_type": "none", "body": None,
                 "auth": {"type": "none"}, "timeout_seconds": 30.0,
                 "outputs": [{"name": "status_text", "path": "status"}],
             }},
            {"id": "on_shipped", "agent_slug": "a", "output_var": "out"},
        ],
        "edges": [{
            "id": "e1", "source": "fetch", "target": "on_shipped",
            "condition": {"output": "status_text", "operator": "equals", "value": "shipped"},
        }],
        "output": "{{fetch.status_text}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    mock_client = _mock_http_client(b'{"status": "pending"}')

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client), \
         patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        step_trace = _exec_result.step_trace

    on_shipped = next(s for s in step_trace if s["node_id"] == "on_shipped")
    assert on_shipped["status"] == "skipped"
    mock_graph.ainvoke.assert_not_called()


@pytest.mark.asyncio
async def test_persist_workflow_run_result_updates_the_row(monkeypatch, session_factory):
    from app.domains.agents.workflows.engine import _persist_workflow_run_result
    from app.models import AgentSettings, AgentWorkflow

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-run-agent", name="Agent", agent_type="standard"))
        session.add(AgentWorkflow(slug="main", enabled=True, is_published=True, assigned_agent_slugs=["wf-run-agent"]))
        await session.commit()

    await _persist_workflow_run_result(
        "wf-run-agent", "main", [{"node_id": "b", "label": "Step B", "reason": "condition not met"}],
    )

    async with session_factory() as session:
        from sqlalchemy import select
        row = await session.scalar(select(AgentWorkflow).where(AgentWorkflow.slug == "main"))
        assert row.last_run_at is not None
        assert row.last_run_skipped_steps == [{"node_id": "b", "label": "Step B", "reason": "condition not met"}]


@pytest.mark.asyncio
async def test_persist_workflow_run_result_is_a_noop_when_no_workflow_row_exists(monkeypatch, session_factory):
    from app.domains.agents.workflows.engine import _persist_workflow_run_result

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    # Should not raise even though no AgentWorkflow row exists for this slug.
    await _persist_workflow_run_result("does-not-exist-agent", "main", [])


@pytest.mark.asyncio
async def test_persist_workflow_run_result_only_updates_the_matching_slug(monkeypatch, session_factory):
    from app.domains.agents.workflows.engine import _persist_workflow_run_result
    from app.models import AgentSettings, AgentWorkflow

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    async with session_factory() as session:
        session.add(AgentSettings(slug="two-wf-agent", name="Agent", agent_type="standard"))
        session.add(AgentWorkflow(slug="offboarding", enabled=True, is_published=True, assigned_agent_slugs=["two-wf-agent"]))
        session.add(AgentWorkflow(slug="onboarding", enabled=True, is_published=True, assigned_agent_slugs=["two-wf-agent"]))
        await session.commit()

    await _persist_workflow_run_result("two-wf-agent", "offboarding", [{"node_id": "x", "label": "X", "reason": "r"}])

    async with session_factory() as session:
        from sqlalchemy import select
        rows = (await session.scalars(
            select(AgentWorkflow).where(AgentWorkflow.slug.in_(["offboarding", "onboarding"]))
        )).all()
        by_slug = {r.slug: r for r in rows}
        assert by_slug["offboarding"].last_run_at is not None
        assert by_slug["onboarding"].last_run_at is None


@pytest.mark.asyncio
async def test_synthesize_input_output_nodes_upgrades_a_legacy_definition():
    from app.domains.agents.workflows.engine import _synthesize_input_output_nodes

    workflow_def = {
        "input_schema": [{"name": "employee_id", "description": "numeric id"}],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "out1"},
            {"id": "step_2", "agent_slug": "b", "output_var": "out2"},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "step_2"}],
        "output": "",
    }

    upgraded = _synthesize_input_output_nodes(workflow_def)

    ids = {n["id"] for n in upgraded["nodes"]}
    assert ids == {"input", "step_1", "step_2", "output"}
    input_node = next(n for n in upgraded["nodes"] if n["id"] == "input")
    assert input_node["input_config"]["fields"] == workflow_def["input_schema"]
    output_node = next(n for n in upgraded["nodes"] if n["id"] == "output")
    # A single bare {{node.var}} placeholder needs no synthesized transform
    # node -- Output.source references it directly.
    assert output_node["output_config"]["source"] == "step_2.out2"
    # step_2 has no outgoing edges -- it's the only leaf, so it's the only
    # node wired into the synthesized Output node.
    output_edges = [e for e in upgraded["edges"] if e["target"] == "output"]
    assert [e["source"] for e in output_edges] == ["step_2"]


@pytest.mark.asyncio
async def test_synthesize_input_output_nodes_composes_a_multi_ref_legacy_template():
    from app.domains.agents.workflows.engine import _synthesize_input_output_nodes

    workflow_def = {
        "input_schema": [],
        "nodes": [
            {"id": "a", "agent_slug": "x", "output_var": "out"},
            {"id": "b", "agent_slug": "y", "output_var": "out"},
        ],
        "edges": [],
        "output": "HR: {{a.out}}\n\nIT: {{b.out}}",
    }

    upgraded = _synthesize_input_output_nodes(workflow_def)

    ids = {n["id"] for n in upgraded["nodes"]}
    assert ids == {"input", "a", "b", "output_compose", "output"}
    compose_node = next(n for n in upgraded["nodes"] if n["id"] == "output_compose")
    assert compose_node["type"] == "transform"
    output_node = next(n for n in upgraded["nodes"] if n["id"] == "output")
    assert output_node["output_config"]["source"] == "output_compose.result"
    # both leaves (a, b -- neither has an outgoing edge) feed the compose node,
    # which alone feeds the output node.
    compose_edges = {e["source"] for e in upgraded["edges"] if e["target"] == "output_compose"}
    assert compose_edges == {"a", "b"}
    output_edges = [e for e in upgraded["edges"] if e["target"] == "output"]
    assert [e["source"] for e in output_edges] == ["output_compose"]


@pytest.mark.asyncio
async def test_synthesize_input_output_nodes_is_a_no_op_on_the_new_shape():
    from app.domains.agents.workflows.engine import _synthesize_input_output_nodes

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "output", "type": "output", "output_config": {"source": "a.out"}},
        ],
        "edges": [],
    }
    assert _synthesize_input_output_nodes(workflow_def) is workflow_def


@pytest.mark.asyncio
async def test_execute_workflow_output_node_resolves_its_source_reference():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "query"}]}},
            {"id": "step_1", "agent_slug": "a", "output_var": "out1",
             "inputs": [{"name": "query", "source": "input.query"}]},
            {"id": "output", "type": "output", "output_config": {"source": "step_1.out1"}},
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "output"}],
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    fake_final_state = {"response_text": "step one result"}
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "step one result"
    output_step = next(s for s in step_trace if s["node_id"] == "output")
    assert output_step["status"] == "ok"
    assert output_step["output"] == "step one result"


@pytest.mark.asyncio
async def test_execute_workflow_summarize_node_calls_the_internal_model():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "query"}]}},
            {"id": "step_1", "agent_slug": "a", "output_var": "out1",
             "inputs": [{"name": "query", "source": "input.query"}]},
            {"id": "summary", "type": "summarize",
             "summarize_config": {"instructions": "Summarize: {{step_1.out1}}"}, "output_var": "output"},
            {"id": "output", "type": "output", "output_config": {"source": "summary.output"}},
        ],
        "edges": [
            {"id": "e1", "source": "step_1", "target": "summary"},
            {"id": "e2", "source": "summary", "target": "output"},
        ],
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    fake_final_state = {"response_text": "step one result"}
    fake_summary_response = AsyncMock(return_value=type("R", (), {"content": "a tidy summary"})())
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build, \
         patch("app.domains.agents.workflows.engine.resolve_internal_model", new=AsyncMock(return_value="gpt-5.6-luna")), \
         patch("app.domains.agents.workflows.engine.get_chat_model") as mock_get_chat_model:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph
        mock_llm = AsyncMock()
        mock_llm.ainvoke = fake_summary_response
        mock_get_chat_model.return_value = mock_llm

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "a tidy summary"
    summary_step = next(s for s in step_trace if s["node_id"] == "summary")
    assert summary_step["status"] == "ok"
    assert summary_step["output"] == "a tidy summary"
    assert "step one result" in summary_step["prompt"]


@pytest.mark.asyncio
async def test_execute_workflow_summarize_node_failure_is_isolated():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "step_1", "agent_slug": "a", "output_var": "out1"},
            {"id": "summary", "type": "summarize",
             "summarize_config": {"instructions": "Summarize: {{step_1.out1}}"}, "output_var": "output"},
            {"id": "output", "type": "output", "output_config": {"source": "summary.output"}},
        ],
        "edges": [
            {"id": "e1", "source": "step_1", "target": "summary"},
            {"id": "e2", "source": "summary", "target": "output"},
        ],
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    fake_final_state = {"response_text": "step one result"}
    with patch("app.domains.agents.graph.builder.build_graph") as mock_build, \
         patch("app.domains.agents.workflows.engine.resolve_internal_model", new=AsyncMock(return_value="gpt-5.6-luna")), \
         patch("app.domains.agents.workflows.engine.get_chat_model") as mock_get_chat_model:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = fake_final_state
        mock_build.return_value = mock_graph
        mock_llm = AsyncMock()
        mock_llm.ainvoke.side_effect = RuntimeError("provider down")
        mock_get_chat_model.return_value = mock_llm

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == ""
    summary_step = next(s for s in step_trace if s["node_id"] == "summary")
    assert summary_step["status"] == "failed"
    assert "provider down" in summary_step["reason"]
    output_step = next(s for s in step_trace if s["node_id"] == "output")
    assert output_step["status"] == "skipped"


@pytest.mark.asyncio
async def test_execute_summarize_step_records_token_usage_when_a_workflow_is_running():
    """Regression: a "summarize" node calls the model directly, outside
    make_agent_node's own tracking -- when running as part of a workflow
    (execution context active), that cost must still be recorded."""
    import asyncio
    from unittest.mock import MagicMock

    from app.core.execution_context import (
        ExecutionContext, reset_execution_context, set_execution_context,
    )
    from app.domains.agents.workflows.engine import _execute_summarize_step

    node_def = {"summarize_config": {"instructions": "Summarize: {{step_1.out1}}"}}
    variables = {"step_1": {"out1": "step one result"}}

    mock_llm = AsyncMock()
    mock_llm.ainvoke = AsyncMock(return_value=MagicMock(
        content="a tidy summary", usage_metadata={"input_tokens": 40, "output_tokens": 8},
    ))
    record_usage = AsyncMock()
    with patch("app.domains.agents.workflows.engine.resolve_internal_model", new=AsyncMock(return_value="gpt-5.6-luna")), \
         patch("app.domains.agents.workflows.engine.get_chat_model", return_value=mock_llm), \
         patch("app.domains.usage.services.token_tracker.record_usage", record_usage):
        token = set_execution_context(ExecutionContext(user_id="user-1", conversation_id="conv-1", agent_slug="hr"))
        try:
            await _execute_summarize_step(node_def, variables)
        finally:
            reset_execution_context(token)
        await asyncio.sleep(0)

    record_usage.assert_called_once_with(
        user_id="user-1", agent_slug="hr", model="gpt-5.6-luna",
        input_tokens=40, output_tokens=8, conversation_id="conv-1", operation="llm_call",
    )


@pytest.mark.asyncio
async def test_jinja_template_to_jmespath_round_trips_through_a_transform_node():
    """The migration-synthesized transform node's JMESPath expression must
    actually reconstruct the original template's text when executed, not
    just look plausible."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "a", "agent_slug": "x", "output_var": "out"},
            {"id": "b", "agent_slug": "y", "output_var": "out"},
        ],
        "edges": [],
        "output": "HR: {{a.out}}\n\nIT: {{b.out}}",
    }
    registry = {"x": _spec("x"), "y": _spec("y")}
    settings_map = {"x": {}, "y": {}}

    async def fake_ainvoke(state, **kwargs):
        agent = state["forced_agent"]
        return {"response_text": "hr steps" if agent == "x" else "it steps"}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke = fake_ainvoke
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "HR: hr steps\n\nIT: it steps"
    assert _abnormal(step_trace) == []


@pytest.mark.asyncio
async def test_jinja_template_to_jmespath_tolerates_a_skipped_reference():
    """Regression: found live against the real "Employee Offboarding"
    workflow -- whenever a conditional branch feeding the legacy `output`
    template was skipped (e.g. finance review only runs when there's an
    outstanding balance), the synthesized output_compose transform failed
    outright with "every declared output failed to evaluate", because
    JMESPath's join() raises a JMESPathTypeError on any None element, and a
    reference to a skipped node's field is exactly that -- the node's key
    is simply absent from `variables`. This silently zeroed out the
    workflow's entire final answer on every run where the branch didn't
    fire, with no visible error anywhere the LLM-facing tool result
    surfaces."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "a", "agent_slug": "x", "output_var": "out"},
            {"id": "b", "agent_slug": "y", "output_var": "out"},
            {"id": "c", "agent_slug": "z", "output_var": "out"},
        ],
        "edges": [{"id": "e1", "source": "a", "target": "b",
                   "condition": {"output": "out", "operator": "contains", "value": "run-b"}}],
        "output": "HR: {{a.out}}\n\nFinance: {{b.out}}",
    }
    registry = {"x": _spec("x"), "y": _spec("y"), "z": _spec("z")}
    settings_map = {"x": {}, "y": {}, "z": {}}

    async def fake_ainvoke(state, **kwargs):
        return {"response_text": "hr steps, no finance needed"}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke = fake_ainvoke
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hello", registry, settings_map)
        result, step_trace = _exec_result.output, _exec_result.step_trace

    assert result == "HR: hr steps, no finance needed\n\nFinance: "
    compose_step = next(s for s in step_trace if s["node_id"] == "output_compose")
    assert compose_step["status"] == "ok"
    output_step = next(s for s in step_trace if s["node_id"] == "output")
    assert output_step["status"] == "ok"


@pytest.mark.asyncio
async def test_agent_declared_output_is_reachable_by_name_in_text_mode():
    """Regression: a declared WorkflowOutput's aliased value used to be
    nested only under step_values["outputs"], not spread to the top level
    the way http/transform outputs are -- so referencing "step_1.summary"
    from elsewhere silently resolved empty even though the (aliased) value
    existed."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "outputs": [{"name": "summary"}]},
        ],
        "edges": [],
        "output": "{{step_1.summary}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "the final answer"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        output, _ = _exec_result.output, _exec_result.step_trace

    assert output == "the final answer"


@pytest.mark.asyncio
async def test_agent_json_response_format_extracts_independent_outputs():
    """response_format=json gives each declared output a real,
    independently-extracted value -- unlike the default text mode, where
    every declared output aliases the identical raw response."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "response_format": "json",
             "outputs": [{"name": "summary"}, {"name": "risk_level"}]},
        ],
        "edges": [],
        "output": "{{step_1.risk_level}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": '{"summary": "all good", "risk_level": "low"}'}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        output, step_trace = _exec_result.output, _exec_result.step_trace

    assert output == "low"
    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert step_1["status"] == "ok"
    # the primary output_var still shows the raw response text, for debugging
    assert step_1["output"] == '{"summary": "all good", "risk_level": "low"}'


@pytest.mark.asyncio
async def test_agent_json_response_format_uses_a_declared_outputs_custom_path():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "response_format": "json",
             "outputs": [{"name": "risk_level", "path": "risk.level"}]},
        ],
        "edges": [],
        "output": "{{step_1.risk_level}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": '{"risk": {"level": "high"}}'}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        output, _ = _exec_result.output, _exec_result.step_trace

    assert output == "high"


@pytest.mark.asyncio
async def test_agent_json_response_format_tolerates_a_json_code_fence():
    """Some models wrap "return ONLY JSON" responses in a ```json fence
    despite being told not to -- strip_json_fence must be applied before
    parsing, the same as the internal-model JSON call sites already do."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "response_format": "json",
             "outputs": [{"name": "summary"}]},
        ],
        "edges": [],
        "output": "{{step_1.summary}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": '```json\n{"summary": "fenced"}\n```'}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        output, _ = _exec_result.output, _exec_result.step_trace

    assert output == "fenced"


@pytest.mark.asyncio
async def test_agent_json_response_format_fails_the_step_on_unparseable_json():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "response_format": "json",
             "outputs": [{"name": "summary"}]},
        ],
        "edges": [],
        "output": "{{step_1.summary}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "not json at all"}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        _, step_trace = _exec_result.output, _exec_result.step_trace

    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert step_1["status"] == "failed"


@pytest.mark.asyncio
async def test_agent_json_response_format_tolerates_one_missing_field_among_several():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "enabled": True,
        "input_schema": [],
        "nodes": [
            {"id": "step_1", "agent_slug": "a", "output_var": "raw", "response_format": "json",
             "outputs": [{"name": "summary"}, {"name": "risk_level"}]},
        ],
        "edges": [],
        "output": "{{step_1.summary}}",
    }
    registry = {"a": _spec("a")}
    settings_map = {"a": {}}

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build:
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": '{"summary": "all good"}'}
        mock_build.return_value = mock_graph

        _exec_result = await _execute_workflow(workflow_def, "hi", registry, settings_map)
        output, step_trace = _exec_result.output, _exec_result.step_trace

    assert output == "all good"
    step_1 = next(s for s in step_trace if s["node_id"] == "step_1")
    assert step_1["status"] == "ok"


def _ask_user_workflow():
    return {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {
                "id": "ask_office", "type": "ask_user", "output_var": "output",
                "ask_user_config": {"question": "Which office?", "answer_type": "text"},
            },
            {"id": "output", "type": "output", "output_config": {"source": "ask_office.output"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "ask_office"},
            {"id": "e2", "source": "ask_office", "target": "output"},
        ],
    }


@pytest.mark.asyncio
async def test_execute_workflow_pauses_on_unanswered_ask_user_node():
    from app.domains.agents.workflows.engine import _execute_workflow

    result = await _execute_workflow(
        workflow_def=_ask_user_workflow(), user_message="hi", registry={}, settings_map={},
    )
    assert result.status == "paused"
    assert result.paused_at_node_id == "ask_office"
    assert result.pending_question == {"question": "Which office?", "answer_type": "text", "options": None}
    assert "ask_office" not in result.variables


@pytest.mark.asyncio
async def test_execute_workflow_resumes_and_completes_with_the_answer():
    from app.domains.agents.workflows.engine import _execute_workflow

    paused = await _execute_workflow(
        workflow_def=_ask_user_workflow(), user_message="hi", registry={}, settings_map={},
    )
    resumed_variables = dict(paused.variables)
    resumed_variables["ask_office"] = {"output": "Paris"}

    result = await _execute_workflow(
        workflow_def=_ask_user_workflow(), user_message="", registry={}, settings_map={},
        resume_variables=resumed_variables, resume_skipped=set(paused.skipped_node_ids or []),
    )
    assert result.status == "completed"
    assert result.output == "Paris"
    ask_step = next(s for s in result.step_trace if s["node_id"] == "ask_office")
    assert ask_step["status"] == "ok"
    assert ask_step["output"] == "Paris"


def _two_branch_ask_user_workflow():
    """Two independent ask_user nodes with no edge between them -- both
    land in the same topological level."""
    return {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "ask_a", "type": "ask_user", "output_var": "output",
             "ask_user_config": {"question": "A?", "answer_type": "text"}},
            {"id": "ask_b", "type": "ask_user", "output_var": "output",
             "ask_user_config": {"question": "B?", "answer_type": "text"}},
            {"id": "output_compose", "type": "transform",
             "transform_config": {"outputs": [{"name": "result", "path": "join(', ', [ask_a.output, ask_b.output])"}]}},
            {"id": "output", "type": "output", "output_config": {"source": "output_compose.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "ask_a"},
            {"id": "e2", "source": "input", "target": "ask_b"},
            {"id": "e3", "source": "ask_a", "target": "output_compose"},
            {"id": "e4", "source": "ask_b", "target": "output_compose"},
            {"id": "e5", "source": "output_compose", "target": "output"},
        ],
    }


@pytest.mark.asyncio
async def test_two_ask_user_nodes_in_one_level_pause_on_the_first_by_id_order():
    from app.domains.agents.workflows.engine import _execute_workflow

    result = await _execute_workflow(
        workflow_def=_two_branch_ask_user_workflow(), user_message="", registry={}, settings_map={},
    )
    assert result.status == "paused"
    assert result.paused_at_node_id == "ask_a"


@pytest.mark.asyncio
async def test_resuming_the_first_pauses_again_on_the_second_not_re_asking_the_first():
    from app.domains.agents.workflows.engine import _execute_workflow

    first_pause = await _execute_workflow(
        workflow_def=_two_branch_ask_user_workflow(), user_message="", registry={}, settings_map={},
    )
    variables = dict(first_pause.variables)
    variables["ask_a"] = {"output": "A answer"}

    second = await _execute_workflow(
        workflow_def=_two_branch_ask_user_workflow(), user_message="", registry={}, settings_map={},
        resume_variables=variables, resume_skipped=set(first_pause.skipped_node_ids or []),
    )
    assert second.status == "paused"
    assert second.paused_at_node_id == "ask_b"


@pytest.mark.asyncio
async def test_resuming_does_not_re_invoke_an_already_completed_http_step(monkeypatch):
    """The core regression this whole design exists to prevent: a
    side-effecting step upstream of the pause must never fire twice."""

    call_count = {"n": 0}

    async def fake_http_step(node_def, variables):
        call_count["n"] += 1
        return {"output": "fetched-once"}

    monkeypatch.setattr(workflows_module, "_execute_http_step", fake_http_step)

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": []}},
            {"id": "fetch", "type": "http", "output_var": "output",
             "http_config": {"method": "GET", "url": "https://example.com"}},
            {"id": "ask", "type": "ask_user", "output_var": "output",
             "ask_user_config": {"question": "Confirm?", "answer_type": "text"}},
            {"id": "output", "type": "output", "output_config": {"source": "ask.output"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "fetch"},
            {"id": "e2", "source": "fetch", "target": "ask"},
            {"id": "e3", "source": "ask", "target": "output"},
        ],
    }

    paused = await workflows_module._execute_workflow(
        workflow_def=workflow_def, user_message="", registry={}, settings_map={},
    )
    assert call_count["n"] == 1

    variables = dict(paused.variables)
    variables["ask"] = {"output": "yes"}
    result = await workflows_module._execute_workflow(
        workflow_def=workflow_def, user_message="", registry={}, settings_map={},
        resume_variables=variables, resume_skipped=set(paused.skipped_node_ids or []),
    )
    assert result.status == "completed"
    assert call_count["n"] == 1  # unchanged -- fetch was not re-run on resume


class _FakePausedRun:
    """Duck-typed stand-in for a WorkflowPausedRun row -- resume_workflow_run
    only reads .variables/.paused_at_node_id/.skipped_node_ids off it."""
    def __init__(self, variables, paused_at_node_id, skipped_node_ids=None):
        self.variables = variables
        self.paused_at_node_id = paused_at_node_id
        self.skipped_node_ids = skipped_node_ids or []


@pytest.mark.asyncio
async def test_resume_workflow_run_injects_the_answer_and_completes():
    from app.domains.agents.workflows.engine import resume_workflow_run

    paused_run = _FakePausedRun(
        variables={"input": {}},
        paused_at_node_id="ask_office",
        skipped_node_ids=[],
    )

    result = await resume_workflow_run(
        paused_run=paused_run, answer="Paris", workflow_def=_ask_user_workflow(),
        registry={}, settings_map={},
    )
    assert result.status == "completed"
    assert result.output == "Paris"


@pytest.mark.asyncio
async def test_resume_workflow_run_can_pause_again_on_a_second_ask_user_node():
    from app.domains.agents.workflows.engine import resume_workflow_run

    paused_run = _FakePausedRun(
        variables={"input": {}},
        paused_at_node_id="ask_a",
        skipped_node_ids=[],
    )

    result = await resume_workflow_run(
        paused_run=paused_run, answer="A answer", workflow_def=_two_branch_ask_user_workflow(),
        registry={}, settings_map={},
    )
    assert result.status == "paused"
    assert result.paused_at_node_id == "ask_b"


async def _make_conversation_for_pending_question(session_factory, agent_slug: str, workflow_slug: str):
    from app.models import AgentSettings, AgentWorkflow, Conversation, User

    async with session_factory() as session:
        session.add(AgentSettings(slug=agent_slug, name="Agent", agent_type="standard"))
        user = User(email=f"{agent_slug}-user@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)

        workflow = AgentWorkflow(slug=workflow_slug, assigned_agent_slugs=[agent_slug])
        session.add(workflow)
        conversation = Conversation(user_id=user.id, entry_agent=agent_slug, title="t")
        session.add(conversation)
        await session.commit()
        await session.refresh(workflow)
        await session.refresh(conversation)
        return conversation.id


def _pending_question_artifact(node_id: str = "ask_office"):
    return {
        "workflow_slug": "shipping", "paused_at_node_id": node_id,
        "pending_question": {"question": "Which office?", "answer_type": "text", "options": None},
        "variables": {"input": {}}, "skipped_node_ids": [],
    }


@pytest.mark.asyncio
async def test_create_pending_question_records_persists_message_and_paused_run(monkeypatch, session_factory):
    from sqlalchemy import select

    from app.domains.agents.workflows.engine import _create_pending_question_records
    from app.models import Message, WorkflowPausedRun

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    conversation_id = await _make_conversation_for_pending_question(session_factory, "wf-pq-agent", "shipping")

    wait_text, new_message_payload = await _create_pending_question_records(
        str(conversation_id), "shipping", _pending_question_artifact(), agent_slug="wf-pq-agent",
    )
    assert "follow-up question" in wait_text
    assert new_message_payload is not None
    assert new_message_payload["pending_question"]["question"] == "Which office?"

    async with session_factory() as session:
        paused = (await session.scalars(
            select(WorkflowPausedRun).where(WorkflowPausedRun.conversation_id == conversation_id)
        )).one()
        message = await session.get(Message, paused.message_id)
        assert message.pending_question["question"] == "Which office?"
        assert message.pending_question["answer"] is None


@pytest.mark.asyncio
async def test_create_pending_question_records_backs_off_instead_of_crashing_on_a_second_call(monkeypatch, session_factory):
    """Regression: two workflow tool calls pausing in the same turn (e.g. the
    model emits two tool calls at once) used to crash the whole turn with a
    UniqueViolationError on workflow_paused_runs' one-per-conversation
    constraint. The second call must back off gracefully instead."""
    from sqlalchemy import select

    from app.domains.agents.workflows.engine import _create_pending_question_records
    from app.models import WorkflowPausedRun

    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    conversation_id = await _make_conversation_for_pending_question(session_factory, "wf-pq-agent-2", "shipping")

    first, first_payload = await _create_pending_question_records(
        str(conversation_id), "shipping", _pending_question_artifact("ask_a"), agent_slug="wf-pq-agent-2",
    )
    second, second_payload = await _create_pending_question_records(
        str(conversation_id), "shipping", _pending_question_artifact("ask_b"), agent_slug="wf-pq-agent-2",
    )

    assert "follow-up question" in first
    assert first_payload is not None
    assert "already pending" in second
    assert second_payload is None

    async with session_factory() as session:
        rows = (await session.scalars(
            select(WorkflowPausedRun).where(WorkflowPausedRun.conversation_id == conversation_id)
        )).all()
        assert len(rows) == 1
        assert rows[0].paused_at_node_id == "ask_a"  # the first pause won, not overwritten


def _email_approval_workflow():
    """The approval-gated email pattern: an ask_user node (options Send /
    Cancel) gates a send_email tool node through a conditional edge. The
    question templates in the recipient so the approver sees real data."""
    return {
        "nodes": [
            {"id": "input", "type": "input",
             "input_config": {"fields": [{"name": "recipient"}, {"name": "subject"}, {"name": "body"}]}},
            {"id": "confirm", "type": "ask_user", "output_var": "output",
             "ask_user_config": {
                 "question": "Send report \"{{input.subject}}\" to {{input.recipient}}?",
                 "answer_type": "options", "options": ["Send", "Cancel"],
             }},
            {"id": "send", "type": "tool", "tool_slug": "send_email", "output_var": "result",
             "inputs": [
                 {"name": "to", "source": "input.recipient"},
                 {"name": "subject", "source": "input.subject"},
                 {"name": "body", "source": "input.body"},
             ],
             "outputs": [{"name": "sent", "path": "sent"}]},
            {"id": "output", "type": "output", "output_config": {"source": "send.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "confirm"},
            {"id": "e2", "source": "confirm", "target": "send",
             "condition": {"output": "output", "operator": "equals", "value": "Send"}},
            {"id": "e3", "source": "send", "target": "output"},
        ],
    }


_EMAIL_INPUT = {"recipient": "client@example.com", "subject": "Q3 report", "body": "See attached."}
_EMAIL_SETTINGS = {
    "a": {"tool_definitions": {"send_email": {"handler_key": "send_email", "description": "Send an email."}}},
}


@pytest.mark.asyncio
async def test_email_approval_workflow_pauses_with_a_templated_question():
    from app.domains.agents.workflows.engine import _execute_workflow

    result = await _execute_workflow(
        _email_approval_workflow(), "", {"a": _spec("a")}, _EMAIL_SETTINGS, input_values=_EMAIL_INPUT,
    )

    assert result.status == "paused"
    assert result.paused_at_node_id == "confirm"
    assert result.pending_question["question"] == 'Send report "Q3 report" to client@example.com?'
    assert result.pending_question["options"] == ["Send", "Cancel"]


@pytest.mark.asyncio
async def test_email_approval_workflow_cancel_skips_the_send_node():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = _email_approval_workflow()
    paused = await _execute_workflow(
        workflow_def, "", {"a": _spec("a")}, _EMAIL_SETTINGS, input_values=_EMAIL_INPUT,
    )
    variables = dict(paused.variables)
    variables["confirm"] = {"output": "Cancel"}

    fake_tool = MagicMock()
    fake_tool.ainvoke = AsyncMock(return_value='{"sent": true}')
    with patch.dict("app.domains.agents.tools.registry.TOOL_REGISTRY", {"send_email": fake_tool}):
        final = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, _EMAIL_SETTINGS,
            resume_variables=variables, resume_skipped=set(paused.skipped_node_ids or []),
        )

    send_step = next(s for s in final.step_trace if s["node_id"] == "send")
    assert send_step["status"] == "skipped"
    fake_tool.ainvoke.assert_not_called()


@pytest.mark.asyncio
async def test_email_approval_workflow_send_invokes_the_tool_with_mapped_args():
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = _email_approval_workflow()
    paused = await _execute_workflow(
        workflow_def, "", {"a": _spec("a")}, _EMAIL_SETTINGS, input_values=_EMAIL_INPUT,
    )
    variables = dict(paused.variables)
    variables["confirm"] = {"output": "Send"}

    fake_tool = MagicMock()
    fake_tool.description = "Send an email."
    fake_tool.ainvoke = AsyncMock(return_value='{"sent": true}')
    with patch.dict("app.domains.agents.tools.registry.TOOL_REGISTRY", {"send_email": fake_tool}):
        final = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, _EMAIL_SETTINGS,
            resume_variables=variables, resume_skipped=set(paused.skipped_node_ids or []),
        )

    send_step = next(s for s in final.step_trace if s["node_id"] == "send")
    assert send_step["status"] == "ok"
    fake_tool.ainvoke.assert_awaited_once_with(
        {"to": "client@example.com", "subject": "Q3 report", "body": "See attached."}
    )


@pytest.mark.asyncio
async def test_tool_node_binds_smtp_connector_when_tool_definition_has_one():
    """A send_email tool definition carrying connector_slug must produce the
    connector-bound tool (tenant SMTP), not the platform-mailer registry one."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "recipient"}]}},
            {"id": "send", "type": "tool", "tool_slug": "send-email-acme", "output_var": "result",
             "inputs": [
                 {"name": "to", "source": "input.recipient"},
                 {"name": "subject", "source": "input.recipient"},
                 {"name": "body", "source": "input.recipient"},
             ]},
            {"id": "output", "type": "output", "output_config": {"source": "send.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "send"},
            {"id": "e2", "source": "send", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            "send-email-acme": {"handler_key": "send_email", "connector_slug": "acme-smtp", "description": "Send via Acme."},
        }},
    }

    bound_tool = MagicMock()
    bound_tool.ainvoke = AsyncMock(return_value='{"sent": true}')
    mock_factory = MagicMock(return_value=bound_tool)
    with patch("app.domains.agents.tools.email.make_email_connector_tool", mock_factory):
        result = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"recipient": "client@example.com"},
        )

    mock_factory.assert_called_once_with("send-email-acme", "acme-smtp", "Send via Acme.")
    bound_tool.ainvoke.assert_awaited_once_with(
        {"to": "client@example.com", "subject": "client@example.com", "body": "client@example.com"}
    )
    send_step = next(s for s in result.step_trace if s["node_id"] == "send")
    assert send_step["status"] == "ok"


@pytest.mark.asyncio
async def test_tool_node_binds_s3_connector_when_tool_definition_has_one():
    """An s3_* tool definition's connector_slug must reach the s3 factory so
    the bucket and prefix scope come from the connector, never the node args."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "folder"}]}},
            {"id": "ls", "type": "tool", "tool_slug": "list-reports", "output_var": "files",
             "inputs": [{"name": "prefix", "source": "input.folder"}]},
            {"id": "output", "type": "output", "output_config": {"source": "ls.files"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "ls"},
            {"id": "e2", "source": "ls", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            "list-reports": {"handler_key": "s3_list_objects", "connector_slug": "acme-s3", "description": "List."},
        }},
    }

    bound_tool = MagicMock()
    bound_tool.ainvoke = AsyncMock(return_value='{"ok": true, "objects": []}')
    mock_factory = MagicMock(return_value=bound_tool)
    with patch("app.domains.agents.tools.s3.make_s3_tool", mock_factory):
        result = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"folder": "exports/q3"},
        )

    mock_factory.assert_called_once_with("list-reports", "acme-s3", "List.", "s3_list_objects", None)
    bound_tool.ainvoke.assert_awaited_once_with({"prefix": "exports/q3"})
    ls_step = next(s for s in result.step_trace if s["node_id"] == "ls")
    assert ls_step["status"] == "ok"


@pytest.mark.asyncio
async def test_tool_node_binds_mcp_connector_and_maps_declared_inputs():
    """An mcp_tool definition dispatches through the shared connector factory:
    the node's named inputs (filtered to the imported schema's declared
    fields) become the remote tool's arguments, and the envelope's parsed
    JSON feeds output extraction."""
    from app.domains.agents.workflows.engine import _execute_workflow

    tool_slug = "mcp-acme-mcp-get-user-deadbeef"
    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "who"}]}},
            {"id": "lookup", "type": "tool", "tool_slug": tool_slug, "output_var": "answer",
             "inputs": [{"name": "q", "source": "input.who"}],
             "outputs": [{"name": "answer", "path": "structured_content.name"}]},
            {"id": "output", "type": "output", "output_config": {"source": "lookup.answer"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "lookup"},
            {"id": "e2", "source": "lookup", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            tool_slug: {
                "handler_key": "mcp_tool",
                "connector_slug": "acme-mcp",
                "description": "Get a user.",
                "resource_scope": {"tool_name": "get_user", "schema_hash": "abc"},
                "input_schema": {"json_schema": {"type": "object"}, "fields": [{"name": "q", "description": "Query"}]},
            },
        }},
    }

    bound_tool = MagicMock()
    bound_tool.name = tool_slug.replace("-", "_")
    bound_tool.ainvoke = AsyncMock(
        return_value='{"ok": true, "content": [{"type": "text", "text": "found"}], "structured_content": {"name": "Ada"}}'
    )
    mock_factory = MagicMock(return_value=bound_tool)
    with patch("app.domains.agents.tools.mcp.make_mcp_tool", mock_factory):
        result = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"who": "ada"},
        )

    mock_factory.assert_called_once()
    bound_tool.ainvoke.assert_awaited_once_with({"q": "ada"})
    lookup_step = next(s for s in result.step_trace if s["node_id"] == "lookup")
    assert lookup_step["status"] == "ok"
    assert result.output == "Ada"


@pytest.mark.asyncio
async def test_mcp_tool_node_coerces_literal_values_by_declared_type():
    """Only the workflow path JSON-decodes literal strings for non-string
    declared properties; chat invocation stays strict."""
    from app.domains.agents.workflows.engine import _execute_workflow

    tool_slug = "mcp-acme-mcp-get-user-deadbeef"
    json_schema = {
        "type": "object",
        "properties": {"q": {"type": "string"}, "n": {"type": "integer"}, "flag": {"type": "boolean"}},
    }
    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "who"}, {"name": "num"}, {"name": "yes"}]}},
            {"id": "lookup", "type": "tool", "tool_slug": tool_slug, "output_var": "result",
             "inputs": [
                 {"name": "q", "source": "input.who"},
                 {"name": "n", "source": "input.num"},
                 {"name": "flag", "source": "input.yes"},
             ]},
            {"id": "output", "type": "output", "output_config": {"source": "lookup.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "lookup"},
            {"id": "e2", "source": "lookup", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            tool_slug: {
                "handler_key": "mcp_tool",
                "connector_slug": "acme-mcp",
                "description": "Get a user.",
                "resource_scope": {"tool_name": "get_user", "schema_hash": "abc"},
                "input_schema": {"json_schema": json_schema, "fields": [{"name": "q"}, {"name": "n"}, {"name": "flag"}]},
            },
        }},
    }

    bound_tool = MagicMock()
    bound_tool.name = tool_slug.replace("-", "_")
    bound_tool.ainvoke = AsyncMock(return_value='{"ok": true, "content": []}')
    with patch("app.domains.agents.tools.mcp.make_mcp_tool", MagicMock(return_value=bound_tool)):
        await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"who": "ada", "num": "42", "yes": "true"},
        )

    bound_tool.ainvoke.assert_awaited_once_with({"q": "ada", "n": 42, "flag": True})


@pytest.mark.asyncio
async def test_mcp_tool_node_preserves_exact_declared_input_names():
    """A declared property name is the exact remote argument key; a long
    name must reach the tool untruncated, or it would be dropped as
    undeclared and sent as a wrong key."""
    from app.domains.agents.workflows.engine import _execute_workflow

    long_name = "p" * 129
    tool_slug = "mcp-acme-mcp-get-user-deadbeef"
    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "v"}]}},
            {"id": "lookup", "type": "tool", "tool_slug": tool_slug, "output_var": "result",
             "inputs": [{"name": long_name, "source": "input.v"}]},
            {"id": "output", "type": "output", "output_config": {"source": "lookup.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "lookup"},
            {"id": "e2", "source": "lookup", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            tool_slug: {
                "handler_key": "mcp_tool",
                "connector_slug": "acme-mcp",
                "description": "Get a user.",
                "resource_scope": {"tool_name": "get_user", "schema_hash": "abc"},
                "input_schema": {
                    "json_schema": {"type": "object", "properties": {long_name: {"type": "string"}}},
                    "fields": [{"name": long_name, "description": ""}],
                },
            },
        }},
    }

    bound_tool = MagicMock()
    bound_tool.name = tool_slug.replace("-", "_")
    bound_tool.ainvoke = AsyncMock(return_value='{"ok": true, "content": []}')
    with patch("app.domains.agents.tools.mcp.make_mcp_tool", MagicMock(return_value=bound_tool)):
        await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"v": "ada"},
        )

    bound_tool.ainvoke.assert_awaited_once_with({long_name: "ada"})


@pytest.mark.asyncio
async def test_tool_node_drops_inputs_not_declared_by_the_tool_schema():
    """A stale generic input row left over from before a tool had an
    input_schema must not reach ainvoke -- it would fail args validation."""
    from app.domains.agents.workflows.engine import _execute_workflow

    workflow_def = {
        "nodes": [
            {"id": "input", "type": "input", "input_config": {"fields": [{"name": "recipient"}]}},
            {"id": "send", "type": "tool", "tool_slug": "send_email", "output_var": "result",
             "inputs": [
                 {"name": "to", "source": "input.recipient"},
                 {"name": "subject", "source": "input.recipient"},
                 {"name": "body", "source": "input.recipient"},
                 {"name": "input", "source": "input.recipient"},
             ]},
            {"id": "output", "type": "output", "output_config": {"source": "send.result"}},
        ],
        "edges": [
            {"id": "e1", "source": "input", "target": "send"},
            {"id": "e2", "source": "send", "target": "output"},
        ],
    }
    settings_map = {
        "a": {"tool_definitions": {
            "send_email": {
                "handler_key": "send_email",
                "description": "Send an email.",
                "input_schema": {"fields": [{"name": "to"}, {"name": "subject"}, {"name": "body"}, {"name": "to_name"}]},
            },
        }},
    }

    fake_tool = MagicMock()
    fake_tool.ainvoke = AsyncMock(return_value='{"sent": true}')
    with patch.dict("app.domains.agents.tools.registry.TOOL_REGISTRY", {"send_email": fake_tool}):
        result = await _execute_workflow(
            workflow_def, "", {"a": _spec("a")}, settings_map,
            input_values={"recipient": "client@example.com"},
        )

    fake_tool.ainvoke.assert_awaited_once_with(
        {"to": "client@example.com", "subject": "client@example.com", "body": "client@example.com"}
    )
    send_step = next(s for s in result.step_trace if s["node_id"] == "send")
    assert send_step["status"] == "ok"
