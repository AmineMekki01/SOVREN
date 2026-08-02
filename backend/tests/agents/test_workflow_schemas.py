import pytest
from pydantic import ValidationError


def test_condition_requires_value_unless_empty_check():
    from app.domains.agents.schemas.workflows import WorkflowCondition

    with pytest.raises(ValidationError):
        WorkflowCondition(operator="equals", value=None)

    # is_empty / is_not_empty don't need a value
    WorkflowCondition(operator="is_empty")
    WorkflowCondition(operator="is_not_empty")
    WorkflowCondition(operator="contains", value="approved")


def test_edge_condition_defaults_to_none():
    from app.domains.agents.schemas.workflows import WorkflowEdge

    edge = WorkflowEdge(id="e1", source="a", target="b")
    assert edge.condition is None


def test_edge_can_carry_a_condition():
    from app.domains.agents.schemas.workflows import WorkflowCondition, WorkflowEdge

    edge = WorkflowEdge(
        id="e1", source="a", target="b",
        condition=WorkflowCondition(output="result", operator="contains", value="approved"),
    )
    assert edge.condition.operator == "contains"
    assert edge.condition.output == "result"


def test_workflow_test_run_request_defaults_input_to_empty_dict():
    from app.domains.agents.schemas.workflows import WorkflowDefinition, WorkflowTestRunRequest

    body = WorkflowTestRunRequest(
        definition=WorkflowDefinition(input_schema=[], nodes=[], edges=[], output=""),
    )
    assert body.input == {}


def test_workflow_test_run_result_shape():
    from app.domains.agents.schemas.workflows import WorkflowStepTrace, WorkflowTestRunResult

    result = WorkflowTestRunResult(
        output="final",
        steps=[
            WorkflowStepTrace(node_id="a", label="Step A", status="ok", prompt="hi", output="hello", duration_ms=12.3),
            WorkflowStepTrace(node_id="b", label="Step B", status="skipped", reason="condition not met", duration_ms=0.0),
        ],
    )
    assert result.steps[0].status == "ok"
    assert result.steps[1].output is None
