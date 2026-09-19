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


def test_edge_waypoints_default_to_none():
    """None means "auto-route" -- every workflow saved before this field
    existed must still parse fine, same reasoning as condition defaulting
    to None above."""
    from app.domains.agents.schemas.workflows import WorkflowEdge

    edge = WorkflowEdge(id="e1", source="a", target="b")
    assert edge.waypoints is None


def test_edge_can_carry_a_dragged_waypoint():
    """Purely cosmetic canvas state (see WorkflowEdge docstring) -- never
    read by workflow execution, but it must round-trip through the schema
    so a user's dragged bend point survives a save/reload."""
    from app.domains.agents.schemas.workflows import WorkflowEdge

    edge = WorkflowEdge(id="e1", source="a", target="b", waypoints=[{"x": 12.5, "y": 34.0}])
    assert edge.waypoints[0].x == 12.5
    assert edge.waypoints[0].y == 34.0


def test_workflow_test_run_request_defaults_input_to_empty_dict():
    from app.domains.agents.schemas.workflows import WorkflowDefinition, WorkflowTestRunRequest

    body = WorkflowTestRunRequest(
        definition=WorkflowDefinition(nodes=[], edges=[]),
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


def test_node_defaults_to_agent_type():
    from app.domains.agents.schemas.workflows import WorkflowNode

    node = WorkflowNode(id="n1", agent_slug="researcher")
    assert node.type == "agent"


def test_agent_type_node_requires_agent_slug():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="n1", type="agent", agent_slug=None)


def test_http_type_node_requires_http_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="n1", type="http")


def test_http_config_builds_with_defaults():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    config = WorkflowHttpConfig(url="https://api.example.com/orders")
    assert config.method == "GET"
    assert config.auth.type == "none"
    assert config.timeout_seconds == 30.0
    assert config.outputs == []


def test_http_config_allows_a_configured_bounded_timeout():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    config = WorkflowHttpConfig(url="https://api.example.com/orders", timeout_seconds=90)
    assert config.timeout_seconds == 90.0

    with pytest.raises(ValidationError):
        WorkflowHttpConfig(url="https://api.example.com/orders", timeout_seconds=600.1)

    with pytest.raises(ValidationError):
        WorkflowHttpConfig(url="https://api.example.com/orders", timeout_seconds=0)


def test_http_auth_config_shape():
    from app.domains.agents.schemas.workflows import WorkflowHttpAuth

    auth = WorkflowHttpAuth(type="bearer", secret_slug="my-api")
    assert auth.type == "bearer"
    assert auth.secret_slug == "my-api"


def test_http_auth_requires_secret_slug_unless_none():
    from app.domains.agents.schemas.workflows import WorkflowHttpAuth

    with pytest.raises(ValidationError):
        WorkflowHttpAuth(type="bearer")
    WorkflowHttpAuth(type="none")


def test_transform_type_node_requires_transform_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="n1", type="transform")


def test_transform_config_requires_at_least_one_output():
    from app.domains.agents.schemas.workflows import WorkflowTransformConfig

    with pytest.raises(ValidationError):
        WorkflowTransformConfig(outputs=[])


def test_http_node_end_to_end_construction():
    from app.domains.agents.schemas.workflows import (
        WorkflowHttpConfig, WorkflowHttpOutput, WorkflowKeyValue, WorkflowNode,
    )

    node = WorkflowNode(
        id="fetch_order",
        type="http",
        http_config=WorkflowHttpConfig(
            method="GET",
            url="https://api.example.com/orders/{{input.order_id}}",
            headers=[WorkflowKeyValue(name="Accept", value="application/json")],
            outputs=[WorkflowHttpOutput(name="order_status", path="status")],
        ),
        output_var="order_status",
    )
    assert node.type == "http"
    assert node.http_config.outputs[0].name == "order_status"


def test_transform_node_end_to_end_construction():
    from app.domains.agents.schemas.workflows import (
        WorkflowNode, WorkflowTransformConfig, WorkflowTransformOutput,
    )

    node = WorkflowNode(
        id="merge",
        type="transform",
        transform_config=WorkflowTransformConfig(
            outputs=[WorkflowTransformOutput(name="combined", path="fetch_order.json.status")],
        ),
        output_var="combined",
    )
    assert node.type == "transform"


def test_workflow_input_declaration_defaults_description_to_empty():
    from app.domains.agents.schemas.workflows import WorkflowInputDeclaration

    decl = WorkflowInputDeclaration(name="employee_id")
    assert decl.description == ""


def test_workflow_input_config_requires_declarations_not_bare_strings():
    from app.domains.agents.schemas.workflows import WorkflowInputConfig

    with pytest.raises(ValidationError):
        WorkflowInputConfig(fields=["employee_id"])

    # the new shape works fine
    WorkflowInputConfig(fields=[{"name": "employee_id", "description": "the employee's numeric id"}])


def test_input_node_requires_input_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="input", type="input")


def test_input_node_accepts_input_config():
    from app.domains.agents.schemas.workflows import WorkflowInputConfig, WorkflowNode

    node = WorkflowNode(id="input", type="input", input_config=WorkflowInputConfig(fields=[{"name": "query"}]))
    assert node.input_config.fields[0].name == "query"


def test_output_node_requires_output_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="output", type="output")


def test_output_node_accepts_a_source_reference():
    from app.domains.agents.schemas.workflows import WorkflowNode, WorkflowOutputConfig

    with pytest.raises(ValidationError):
        WorkflowOutputConfig()

    node = WorkflowNode(
        id="output", type="output",
        output_config=WorkflowOutputConfig(source="finance_review.reconciliation_plan"),
    )
    assert node.output_config.source == "finance_review.reconciliation_plan"


def test_agent_node_defaults_to_text_response_format():
    from app.domains.agents.schemas.workflows import WorkflowNode

    node = WorkflowNode(id="a", agent_slug="agent-a")
    assert node.response_format == "text"


def test_agent_node_accepts_json_response_format_with_declared_outputs():
    from app.domains.agents.schemas.workflows import WorkflowNode

    node = WorkflowNode(
        id="a", agent_slug="agent-a", response_format="json",
        outputs=[{"name": "summary"}, {"name": "risk_level", "path": "risk.level"}],
    )
    assert node.response_format == "json"
    assert node.outputs[1].path == "risk.level"


def test_json_response_format_requires_at_least_one_declared_output():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="a", agent_slug="agent-a", response_format="json")


def test_json_response_format_is_rejected_on_non_agent_nodes():
    from app.domains.agents.schemas.workflows import WorkflowNode, WorkflowTransformConfig

    with pytest.raises(ValidationError):
        WorkflowNode(
            id="a", type="transform", response_format="json",
            transform_config=WorkflowTransformConfig(outputs=[{"name": "x", "path": "a.b"}]),
        )


def test_workflow_output_path_defaults_to_none():
    from app.domains.agents.schemas.workflows import WorkflowOutput

    assert WorkflowOutput(name="summary").path is None


def test_summarize_node_requires_summarize_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="s1", type="summarize")


def test_summarize_node_accepts_instructions():
    from app.domains.agents.schemas.workflows import WorkflowNode, WorkflowSummarizeConfig

    with pytest.raises(ValidationError):
        WorkflowSummarizeConfig()

    node = WorkflowNode(
        id="s1", type="summarize",
        summarize_config=WorkflowSummarizeConfig(instructions="Summarize the above."),
    )
    assert node.summarize_config.instructions == "Summarize the above."


def test_ask_user_config_requires_options_when_answer_type_is_options():
    from app.domains.agents.schemas.workflows import WorkflowAskUserConfig

    with pytest.raises(ValidationError):
        WorkflowAskUserConfig(question="Which office?", answer_type="options")
    WorkflowAskUserConfig(question="Which office?", answer_type="options", options=["Paris", "Berlin"])


def test_ask_user_config_defaults_to_free_text():
    from app.domains.agents.schemas.workflows import WorkflowAskUserConfig

    config = WorkflowAskUserConfig(question="Anything else?")
    assert config.answer_type == "text"
    assert config.options is None


def test_ask_user_type_node_requires_ask_user_config():
    from app.domains.agents.schemas.workflows import WorkflowNode

    with pytest.raises(ValidationError):
        WorkflowNode(id="ask1", type="ask_user")


def test_ask_user_node_end_to_end_construction():
    from app.domains.agents.schemas.workflows import WorkflowAskUserConfig, WorkflowNode

    node = WorkflowNode(
        id="ask_shipping_office", type="ask_user",
        ask_user_config=WorkflowAskUserConfig(
            question="Which office should we ship to?", answer_type="options",
            options=["Paris", "Berlin", "Remote"],
        ),
    )
    assert node.type == "ask_user"
    assert node.output_var == "output"
    assert node.ask_user_config.options == ["Paris", "Berlin", "Remote"]
