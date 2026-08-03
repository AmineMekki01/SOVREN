import pytest
from unittest.mock import AsyncMock, patch

from app.domains.agents.catalogue import DEFAULT_MODEL


def _spec(slug: str):
    from app.domains.agents.graph import AgentSpec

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
    from app.domains.agents.graph import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    assert tool.name == "run_offboarding"
    assert tool.description == "Use this when the user asks to offboard an employee."


def test_make_workflow_tool_args_schema_matches_input_schema():
    from app.domains.agents.graph import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    fields = tool.args_schema.model_fields
    assert "employee_id" in fields
    assert fields["employee_id"].description == "the employee's numeric id"


@pytest.mark.asyncio
async def test_make_workflow_tool_invocation_calls_execute_workflow_with_extracted_args():
    from app.domains.agents.graph import make_workflow_tool

    tool = make_workflow_tool("hr_specialist-1", _workflow_row(), {"helper": _spec("helper")}, {"helper": {}})

    with patch("app.domains.agents.graph.build_graph") as mock_build, \
         patch("app.domains.agents.graph._persist_workflow_run_result", AsyncMock()):
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {"response_text": "done"}
        mock_build.return_value = mock_graph

        result = await tool.ainvoke({"employee_id": "1"})

    assert result == "done"
    first_call_state = mock_graph.ainvoke.call_args_list[0].args[0]
    assert "1" in first_call_state["messages"][0].content
