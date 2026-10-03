import pytest

from app.domains.agents.schemas.workflows import (
    WorkflowCondition,
    WorkflowDefinition,
    WorkflowEdge,
    WorkflowInput,
    WorkflowInputConfig,
    WorkflowNode,
    WorkflowOutputConfig,
)
from app.domains.agents.workflows.validation import (
    MAX_WORKFLOW_NODES,
    topological_levels,
    validate_workflow_definition,
)


def _node(node_id: str, agent_slug: str = "agent-a") -> WorkflowNode:
    return WorkflowNode(id=node_id, agent_slug=agent_slug, output_var="output", instructions="Do the thing.")


def _input_node() -> WorkflowNode:
    return WorkflowNode(id="input", type="input", input_config=WorkflowInputConfig(fields=[{"name": "query"}]))


def _output_node(source: str = "a.output") -> WorkflowNode:
    return WorkflowNode(
        id="output", type="output",
        output_config=WorkflowOutputConfig(source=source),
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
    """Wires every node with no outgoing edge (i.e. every leaf of the given
    work graph) into "output", mirroring how a real workflow -- authored on
    canvas or migrated from a legacy definition -- always guarantees Output
    runs last. Output's source defaults to the last given node's output,
    which is now safe to reference since it's guaranteed to run first."""
    edges = list(edges or [])
    sources_with_outgoing = {e.source for e in edges}
    for n in nodes:
        if n.id not in sources_with_outgoing:
            edges.append(WorkflowEdge(id=f"{n.id}-to-output", source=n.id, target="output"))
    output_source = f"{nodes[-1].id}.output" if nodes else "input.query"
    return WorkflowDefinition(nodes=[_input_node(), *nodes, _output_node(output_source)], edges=edges)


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


def test_validate_workflow_definition_accepts_literal_input_values():
    definition = _definition([_node("a")])
    next(n for n in definition.nodes if n.id == "a").inputs = [
        WorkflowInput(name="to", source="ops@acme.com"),
        WorkflowInput(name="subject", source="Weekly report"),
    ]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_accepts_literal_and_template_output_source():
    from app.domains.agents.schemas.workflows import WorkflowOutputConfig

    definition = _definition(
        [_node("a"), _node("b")],
        [WorkflowEdge(id="e1", source="a", target="b")],
    )
    out = next(n for n in definition.nodes if n.id == "output")
    out.output_config = WorkflowOutputConfig(source="Result: {{a.output}}")
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise

    out.output_config = WorkflowOutputConfig(source="done")
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise

    out.output_config = WorkflowOutputConfig(source="Result: {{ghost_step.output}}")
    with pytest.raises(ValueError, match="ghost_step"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_checks_refs_inside_input_templates():
    definition = _definition(
        [_node("a"), _node("b")],
        [WorkflowEdge(id="e1", source="a", target="b")],
    )
    next(n for n in definition.nodes if n.id == "b").inputs = [
        WorkflowInput(name="subject", source="Report for {{a.output}}")
    ]
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise

    next(n for n in definition.nodes if n.id == "b").inputs = [
        WorkflowInput(name="subject", source="Report for {{ghost_step.output}}")
    ]
    with pytest.raises(ValueError, match="ghost_step"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_accepts_http_config_referencing_earlier_node():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            _node("a"),
            WorkflowNode(
                id="fetch", type="http",
                http_config=WorkflowHttpConfig(url="https://api.example.com/{{a.output}}"),
            ),
            _output_node("fetch.output"),
        ],
        edges=[
            WorkflowEdge(id="e1", source="a", target="fetch"),
            WorkflowEdge(id="e2", source="fetch", target="output"),
        ],
    )
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_http_and_requires_allowlist_for_templated_host():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    insecure = _definition([
        WorkflowNode(id="fetch", type="http", http_config=WorkflowHttpConfig(url="http://api.example.com/orders")),
    ])
    with pytest.raises(ValueError, match="HTTPS"):
        validate_workflow_definition(insecure, accessible_agent_slugs={"agent-a"})

    templated_host = _definition([
        WorkflowNode(
            id="fetch",
            type="http",
            http_config=WorkflowHttpConfig(url="https://{{input.host}}/orders"),
        ),
    ])
    with pytest.raises(ValueError, match="allowed_hosts"):
        validate_workflow_definition(templated_host, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_enforces_the_tenant_http_timeout_limit():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = _definition([
        WorkflowNode(
            id="fetch", type="http",
            http_config=WorkflowHttpConfig(
                url="https://api.example.com/orders", timeout_seconds=180,
            ),
        ),
    ])
    with pytest.raises(ValueError, match="120-second limit"):
        validate_workflow_definition(definition, accessible_agent_slugs=set())

    validate_workflow_definition(
        definition, accessible_agent_slugs=set(), max_http_timeout_seconds=180,
    )


def test_validate_workflow_definition_rejects_http_config_referencing_a_same_level_node():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            _node("a"),
            WorkflowNode(
                id="fetch", type="http",
                http_config=WorkflowHttpConfig(url="https://api.example.com/{{a.output}}"),
            ),
            _output_node("fetch.output"),
        ],
        # No edge from a to fetch -- they're both level 0, so fetch can't
        # reference a's output yet.
        edges=[WorkflowEdge(id="e1", source="fetch", target="output")],
    )
    with pytest.raises(ValueError, match="http_config.url"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_accepts_transform_referencing_earlier_node():
    from app.domains.agents.schemas.workflows import WorkflowTransformConfig, WorkflowTransformOutput

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            _node("a"),
            WorkflowNode(
                id="reshape", type="transform",
                transform_config=WorkflowTransformConfig(outputs=[WorkflowTransformOutput(name="x", path="a.output")]),
            ),
            _output_node("reshape.x"),
        ],
        edges=[
            WorkflowEdge(id="e1", source="a", target="reshape"),
            WorkflowEdge(id="e2", source="reshape", target="output"),
        ],
    )
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_transform_referencing_a_same_level_node():
    from app.domains.agents.schemas.workflows import WorkflowTransformConfig, WorkflowTransformOutput

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            _node("a"),
            WorkflowNode(
                id="reshape", type="transform",
                transform_config=WorkflowTransformConfig(outputs=[WorkflowTransformOutput(name="x", path="a.output")]),
            ),
            _output_node("reshape.x"),
        ],
        edges=[WorkflowEdge(id="e1", source="reshape", target="output")],
    )
    with pytest.raises(ValueError, match="transform_config.outputs"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_tolerates_unknown_bare_ref_in_transform_path():
    """Transform paths are raw JMESPath, scanned with a best-effort regex --
    a token that merely looks like `node_id.field` but doesn't match any
    real node (function args, literals, coincidental dots) must not be
    treated as a broken reference the way an explicit {{...}} template or
    an output/agent-input `source` field would be."""
    from app.domains.agents.schemas.workflows import WorkflowTransformConfig, WorkflowTransformOutput

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            WorkflowNode(
                id="reshape", type="transform",
                transform_config=WorkflowTransformConfig(
                    outputs=[WorkflowTransformOutput(name="x", path="not_a_real_node.field")],
                ),
            ),
            _output_node("reshape.x"),
        ],
        edges=[WorkflowEdge(id="e1", source="reshape", target="output")],
    )
    validate_workflow_definition(definition, accessible_agent_slugs=set())  # must not raise


def test_validate_workflow_definition_rejects_output_source_referencing_a_nonexistent_node():
    definition = _definition([_node("a")])
    next(n for n in definition.nodes if n.id == "output").output_config.source = "ghost_step.output"
    with pytest.raises(ValueError, match="ghost_step"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_rejects_summarize_referencing_a_same_level_node():
    from app.domains.agents.schemas.workflows import WorkflowSummarizeConfig

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            WorkflowNode(
                id="summarize", type="summarize",
                summarize_config=WorkflowSummarizeConfig(instructions="Summarize {{a.output}}"),
            ),
            _node("a"),
            _output_node("summarize.output"),
        ],
        # No edge from a to summarize -- both are level 0, so this is a
        # same-level (not guaranteed-earlier) reference.
        edges=[
            WorkflowEdge(id="e1", source="summarize", target="output"),
            WorkflowEdge(id="e2", source="a", target="output"),
        ],
    )
    with pytest.raises(ValueError, match="summarize_config.instructions"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_accepts_condition_matching_default_output_var():
    definition = _definition(
        [_node("a"), _node("b")],
        [WorkflowEdge(
            id="e1", source="a", target="b",
            condition=WorkflowCondition(output="output", operator="equals", value="yes"),
        )],
    )
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_rejects_condition_defaulting_against_a_custom_output_var():
    """The exact footgun: a's real output_var is "result", but the edge's
    condition doesn't override the "output" default -- it would always
    resolve empty and the branch would never fire."""
    a = WorkflowNode(id="a", agent_slug="agent-a", output_var="result")
    definition = _definition(
        [a, _node("b")],
        [WorkflowEdge(id="e1", source="a", target="b", condition=WorkflowCondition(operator="equals", value="yes"))],
    )
    with pytest.raises(ValueError, match="'a'"):
        validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})


def test_validate_workflow_definition_accepts_condition_matching_a_custom_output_var():
    a = WorkflowNode(id="a", agent_slug="agent-a", output_var="result", instructions="Do the thing.")
    definition = _definition(
        [a, _node("b")],
        [WorkflowEdge(
            id="e1", source="a", target="b",
            condition=WorkflowCondition(output="result", operator="equals", value="yes"),
        )],
    )
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_validate_workflow_definition_accepts_condition_matching_a_declared_agent_output_name():
    a = WorkflowNode(id="a", agent_slug="agent-a", outputs=[{"name": "risk_level"}], instructions="Do the thing.")
    definition = _definition(
        [a, _node("b")],
        [WorkflowEdge(
            id="e1", source="a", target="b",
            condition=WorkflowCondition(output="risk_level", operator="equals", value="high"),
        )],
    )
    validate_workflow_definition(definition, accessible_agent_slugs={"agent-a"})  # must not raise


def test_non_agent_nodes_skip_the_agent_accessibility_check():
    from app.domains.agents.schemas.workflows import WorkflowHttpConfig

    definition = WorkflowDefinition(
        nodes=[
            _input_node(),
            WorkflowNode(
                id="fetch", type="http",
                http_config=WorkflowHttpConfig(url="https://api.example.com/x"),
            ),
            _output_node("fetch.output"),
        ],
        edges=[WorkflowEdge(id="e1", source="fetch", target="output")],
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


def test_ask_user_question_template_ref_to_unknown_node_is_rejected():
    from app.domains.agents.schemas.workflows import WorkflowAskUserConfig

    ask = WorkflowNode(
        id="confirm", type="ask_user", output_var="output",
        ask_user_config=WorkflowAskUserConfig(
            question="Send to {{missing.value}}?", answer_type="options", options=["Send", "Cancel"],
        ),
    )
    definition = _definition([ask], edges=[WorkflowEdge(id="e", source="input", target="confirm")])
    with pytest.raises(ValueError, match="no node 'missing'"):
        validate_workflow_definition(definition, {"agent-a"})


def test_ask_user_question_can_reference_input_and_earlier_nodes():
    from app.domains.agents.schemas.workflows import WorkflowAskUserConfig

    draft = _node("draft")
    ask = WorkflowNode(
        id="confirm", type="ask_user", output_var="output",
        ask_user_config=WorkflowAskUserConfig(
            question="Send {{draft.output}} to {{input.query}}?", answer_type="options",
            options=["Send", "Cancel"],
        ),
    )
    definition = _definition(
        [draft, ask],
        edges=[
            WorkflowEdge(id="e1", source="input", target="draft"),
            WorkflowEdge(id="e2", source="draft", target="confirm"),
        ],
    )
    validate_workflow_definition(definition, {"agent-a"})
