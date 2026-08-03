import pytest

from app.domains.agents.schemas.workflows import WorkflowDefinition, WorkflowEdge, WorkflowInput, WorkflowNode
from app.domains.agents.workflow_validation import (
    MAX_WORKFLOW_NODES,
    topological_levels,
    validate_workflow_definition,
)


def _node(node_id: str, agent_slug: str = "agent-a") -> WorkflowNode:
    return WorkflowNode(id=node_id, agent_slug=agent_slug, output_var="output")


def test_topological_levels_orders_a_simple_chain():
    nodes = {"a": {"id": "a"}, "b": {"id": "b"}}
    edges = [{"source": "a", "target": "b"}]
    assert topological_levels(nodes, edges) == [["a"], ["b"]]


def test_topological_levels_groups_independent_nodes_into_one_level():
    nodes = {"a": {"id": "a"}, "b": {"id": "b"}, "c": {"id": "c"}}
    edges = [{"source": "a", "target": "c"}, {"source": "b", "target": "c"}]
    levels = topological_levels(nodes, edges)
    assert sorted(levels[0]) == ["a", "b"]
    assert levels[1] == ["c"]


def test_topological_levels_raises_on_a_cycle():
    nodes = {"a": {"id": "a"}, "b": {"id": "b"}}
    edges = [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}]
    with pytest.raises(ValueError, match="cycle"):
        topological_levels(nodes, edges)


def _definition(nodes: list[WorkflowNode], edges: list[WorkflowEdge] | None = None) -> WorkflowDefinition:
    return WorkflowDefinition(
        input_schema=[{"name": "query"}], nodes=nodes, edges=edges or [], output="{{a.output}}",
    )


def test_validate_workflow_definition_accepts_a_valid_dag():
    definition = _definition([_node("a"), _node("b")], [WorkflowEdge(id="e1", source="a", target="b")])
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_edge_to_unknown_node():
    definition = _definition([_node("a")], [WorkflowEdge(id="e1", source="a", target="ghost")])
    with pytest.raises(ValueError, match="ghost"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_inaccessible_agent_slug():
    definition = _definition([_node("a", agent_slug="not-your-agent")])
    with pytest.raises(ValueError, match="not-your-agent"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_a_cycle():
    definition = _definition(
        [_node("a"), _node("b")],
        [WorkflowEdge(id="e1", source="a", target="b"), WorkflowEdge(id="e2", source="b", target="a")],
    )
    with pytest.raises(ValueError, match="cycle"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_over_node_cap():
    nodes = [_node(f"n{i}") for i in range(MAX_WORKFLOW_NODES + 1)]
    definition = _definition(nodes)
    with pytest.raises(ValueError, match=str(MAX_WORKFLOW_NODES)):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_accepts_input_referencing_earlier_node():
    definition = _definition(
        [_node("a"), _node("b")],
        [WorkflowEdge(id="e1", source="a", target="b")],
    )
    definition.nodes[1].inputs = [WorkflowInput(name="ctx", source="a.output")]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_accepts_input_referencing_input_query():
    definition = _definition([_node("a")])
    definition.nodes[0].inputs = [WorkflowInput(name="q", source="input.query")]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_input_referencing_a_later_or_same_level_node():
    """a and b have no edge between them, so they're in the same level --
    b's input can't reference a, since a isn't guaranteed to have run yet."""
    definition = _definition([_node("a"), _node("b")])
    definition.nodes[1].inputs = [WorkflowInput(name="ctx", source="a.output")]
    with pytest.raises(ValueError, match="a"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_input_referencing_a_nonexistent_node():
    definition = _definition([_node("a")])
    definition.nodes[0].inputs = [WorkflowInput(name="ctx", source="ghost_step.output")]
    with pytest.raises(ValueError, match="ghost_step"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_non_agent_nodes_skip_the_agent_accessibility_check():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = WorkflowDefinition(
        input_schema=[{"name": "query"}],
        nodes=[
            WorkflowNode(
                id="fetch", type="http",
                http_config=WorkflowHttpConfig(url="https://api.example.com/x"),
            ),
        ],
        edges=[],
        output="{{fetch.body}}",
    )
    # No accessible agents at all -- must not raise, since this node isn't an agent step.
    validate_workflow_definition(definition, accessible_agent_slugs=set())
