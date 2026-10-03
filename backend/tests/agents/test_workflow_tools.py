import pytest
from unittest.mock import AsyncMock, patch

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL


def _spec(slug: str):
    from app.domains.agents.graph.builder import AgentSpec

    return AgentSpec(
        slug=slug, name=slug, description=f"{slug} test agent", system_prompt=f"You are {slug}.",
        default_model=DEFAULT_MODEL, tools=[], is_orchestrator=False,
        is_router=False, routes_to=[], agent_type="standard", research_config=None,
    )


def _workflow_row(slug="offboarding"):
    return {
        "slug": slug,
        "trigger_description": "Use this when the user asks to offboard an employee.",
        "description": "Offboards an employee.",
        "definition": {
            "input_schema": [{"name": "employee_id", "description": "the employee's numeric id"}],
            "nodes": [{"id": "step_1", "agent_slug": "helper", "output_var": "out",
                       "inputs": [{"name": "employee_id", "source": "input.employee_id"}]}],
            "edges": [], "output": "{{step_1.out}}",
        },
    }


def test_make_workflow_tool_has_a_run_prefixed_name_and_trigger_description():
    from app.domains.agents.workflows.engine import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    assert tool.name == "run_offboarding"
    assert tool.description == "Use this when the user asks to offboard an employee."


def test_make_workflow_tool_args_schema_matches_input_schema():
    from app.domains.agents.workflows.engine import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    fields = tool.args_schema.model_fields
    assert "employee_id" in fields
    assert fields["employee_id"].description == "the employee's numeric id"


@pytest.mark.asyncio
async def test_make_workflow_tool_invocation_calls_execute_workflow_with_extracted_args():
    from app.domains.agents.workflows.engine import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build, \
         patch("app.domains.agents.workflows.engine._persist_workflow_run_result", AsyncMock()):
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        result = await tool.ainvoke({"employee_id": "1"})

    assert result == "done"
    first_call_state = mock_graph.ainvoke.call_args_list[0].args[0]
    assert "1" in first_call_state["messages"][0].content


@pytest.mark.asyncio
async def test_make_workflow_tool_returns_content_and_artifact(monkeypatch):
    """response_format="content_and_artifact" lets the tool return the
    LLM-facing string and a structured step trace the LLM never sees -- the
    trace is what ends up in chat as Message.workflow_runs. Calling
    .coroutine directly bypasses BaseTool's tool_call_id handling entirely,
    getting the raw (content, artifact) tuple _run itself produces."""
    from app.domains.agents.workflows.engine import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})
    assert tool.response_format == "content_and_artifact"

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build, \
         patch("app.domains.agents.workflows.engine._persist_workflow_run_result", AsyncMock()):
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        content, artifact = await tool.coroutine(employee_id="1")

    assert content == "done"
    assert artifact["workflow_slug"] == "offboarding"
    assert artifact["workflow_name"] == "offboarding"  # _workflow_row() has no "name" -- falls back to slug
    assert artifact["output"] == "done"
    step_1 = next(s for s in artifact["steps"] if s["node_id"] == "step_1")
    assert step_1["status"] == "ok"


@pytest.mark.asyncio
async def test_ainvoke_without_a_tool_call_dict_silently_drops_the_artifact(monkeypatch):
    """Regression-documentation test: LangChain's BaseTool._format_output
    only preserves a content_and_artifact tool's artifact when invoked with
    a proper ToolCall-shaped input ({"name", "args", "id", "type":
    "tool_call"}) -- passing bare args, or args plus a `tool_call_id`
    kwarg, both silently discard the artifact (the kwarg form doesn't even
    work -- _prep_run_args raises "multiple values for tool_call_id" since
    it already derives tool_call_id from the input dict). This is why the
    tools-node dispatch site (graph.py's make_tools_node) must invoke with
    the whole normalized tool-call dict, not just its `args` -- see
    test_agent_graph_tools_node.py for that half."""
    from app.domains.agents.workflows.engine import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    with patch("app.domains.agents.graph.builder.build_graph") as mock_build, \
         patch("app.domains.agents.workflows.engine._persist_workflow_run_result", AsyncMock()):
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        bare_args_result = await tool.ainvoke({"employee_id": "1"})
        tool_call_result = await tool.ainvoke(
            {"name": tool.name, "args": {"employee_id": "1"}, "id": "call_1", "type": "tool_call"}
        )

    assert bare_args_result == "done"  # bare string -- artifact silently dropped
    assert tool_call_result.content == "done"
    assert tool_call_result.artifact["workflow_slug"] == "offboarding"
