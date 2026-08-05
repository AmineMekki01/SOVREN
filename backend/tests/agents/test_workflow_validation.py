import pytest

from app.domains.agents.schemas.workflows import (
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowInput,
    WorkflowInputConfig,
    WorkflowNode,
    WorkflowOutputConfig,
)
from app.domains.agents.workflow_validation import (
    MAX_WORKFLOW_NODES,
    topological_levels,
    validate_workflow_definition,
)


def _node(node_id: str, agent_slug: str = "agent-a") -> WorkflowNode:
    return WorkflowNode(id=node_id, agent_slug=agent_slug, output_var="output")


def _input_node() -> WorkflowNode:
    return WorkflowNode(id="input", type="input", input_config=WorkflowInputConfig(fields=[{"name": "query"}]))


def _output_node() -> WorkflowNode:
    return WorkflowNode(
        id="output", type="output",
        output_config=WorkflowOutputConfig(source="a.output"),
    )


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
    return WorkflowDefinition(nodes=[_input_node(), *nodes, _output_node()], edges=edges or [])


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
    next(n for n in definition.nodes if n.id == "b").inputs = [WorkflowInput(name="ctx", source="a.output")]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_accepts_input_referencing_input_query():
    definition = _definition([_node("a")])
    next(n for n in definition.nodes if n.id == "a").inputs = [WorkflowInput(name="q", source="input.query")]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_input_referencing_a_later_or_same_level_node():
    """a and b have no edge between them, so they're in the same level --
    b's input can't reference a, since a isn't guaranteed to have run yet."""
    definition = _definition([_node("a"), _node("b")])
    next(n for n in definition.nodes if n.id == "b").inputs = [WorkflowInput(name="ctx", source="a.output")]
    with pytest.raises(ValueError, match="a"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_input_referencing_a_nonexistent_node():
    definition = _definition([_node("a")])
    next(n for n in definition.nodes if n.id == "a").inputs = [WorkflowInput(name="ctx", source="ghost_step.output")]
    with pytest.raises(ValueError, match="ghost_step"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_non_agent_nodes_skip_the_agent_accessibility_check():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            WorkflowNode(
                id="fetch", type="http",
                http_config=WorkflowHttpConfig(url="https://api.example.com/x"),
            ),
            _output_node(),
        ],
        edges=[],
    )
    # No accessible agents at all -- must not raise, since this node isn't an agent step.
    validate_workflow_definition(definition, accessible_agent_slugs=set())


def test_validate_workflow_definition_rejects_missing_input_node():
    definition = WorkflowDefinition(nodes=[_node("a"), _output_node()], edges=[])
    with pytest.raises(ValueError, match="Input node"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_missing_output_node():
    definition = WorkflowDefinition(nodes=[_input_node(), _node("a")], edges=[])
    with pytest.raises(ValueError, match="Output node"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_node_cap_excludes_input_and_output():
    """Input/Output are structural bookends, not work the admin authored --
    they shouldn't eat into the 15-node budget."""
    nodes = [_node(f"n{i}") for i in range(MAX_WORKFLOW_NODES)]
    definition = _definition(nodes)
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise
