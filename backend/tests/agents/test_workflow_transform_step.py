import pytest


def _transform_node(outputs, output_var="output"):
    return {
        "id": "merge", "type": "transform", "output_var": output_var,
        "transform_config": {"outputs": outputs},
    }


def test_transform_step_extracts_from_multi_node_variables():
    from app.domains.agents.workflows.engine import _execute_transform_step

    variables = {
        "input": {"order_id": "42"},
        "fetch_order": {"json": {"status": "shipped"}, "output": "raw"},
    }
    node = _transform_node([{"name": "status", "path": "fetch_order.json.status"}], output_var="status")

    step_values = _execute_transform_step(node, variables)

    assert step_values["status"] == "shipped"  # output_var="status" -> primary value keyed under "status"
    assert step_values["outputs"] == {"status": "shipped"}


def test_transform_step_combines_multiple_outputs():
    from app.domains.agents.workflows.engine import _execute_transform_step

    variables = {
        "a": {"output": "hello"},
        "b": {"output": "world"},
    }
    node = _transform_node([
        {"name": "first", "path": "a.output"},
        {"name": "second", "path": "b.output"},
    ], output_var="first")

    step_values = _execute_transform_step(node, variables)

    assert step_values["first"] == "hello"
    assert step_values["second"] == "world"


def test_transform_step_partial_failure_does_not_fail_the_step():
    from app.domains.agents.workflows.engine import _execute_transform_step

    variables = {"a": {"output": "hello"}}
    node = _transform_node([
        {"name": "good", "path": "a.output"},
        {"name": "bad", "path": "[invalid jmespath((("},
    ], output_var="good")

    step_values = _execute_transform_step(node, variables)

    assert step_values["good"] == "hello"
    assert step_values["bad"] is None


def test_transform_step_all_outputs_failing_raises():
    from app.domains.agents.workflows.engine import _execute_transform_step

    node = _transform_node([{"name": "bad", "path": "[invalid jmespath((("}])

    with pytest.raises(ValueError, match="[Tt]ransform"):
        _execute_transform_step(node, {"a": {"output": "hello"}})


def test_transform_step_output_var_falls_back_to_first_output_when_unmatched():
    from app.domains.agents.workflows.engine import _execute_transform_step

    node = _transform_node([{"name": "only", "path": "a.output"}], output_var="output")
    step_values = _execute_transform_step(node, {"a": {"output": "hello"}})

    assert step_values["output"] == "hello"
