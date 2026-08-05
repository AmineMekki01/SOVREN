"""Shared DAG validation for agent workflows: used both to reject a bad
definition at save time (routers/workflows.py) and, as a defense-in-depth
backstop, to order execution (graph.py's _execute_workflow)."""

from app.domains.agents.schemas.workflows import WorkflowDefinition

MAX_WORKFLOW_NODES = 15
MAX_WORKFLOWS_PER_AGENT = 10


def topological_levels(nodes: dict[str, dict], edges: list[dict]) -> list[list[str]]:
    """Group node ids into levels safe to execute in parallel, in dependency
    order. Raises ValueError if the graph contains a cycle."""
    adj: dict[str, list[str]] = {n_id: [] for n_id in nodes}
    in_degree: dict[str, int] = {n_id: 0 for n_id in nodes}
    for e in edges:
        src, tgt = e.get("source"), e.get("target")
        if src in adj and tgt in in_degree:
            adj[src].append(tgt)
            in_degree[tgt] += 1

    levels: list[list[str]] = []
    remaining = set(nodes.keys())
    while remaining:
        level = [n_id for n_id in remaining if in_degree[n_id] == 0]
        if not level:
            raise ValueError("Workflow contains a cycle")
        levels.append(level)
        for n_id in level:
            remaining.discard(n_id)
            for nxt in adj.get(n_id, []):
                in_degree[nxt] -= 1
    return levels


def validate_workflow_definition(
    definition: WorkflowDefinition, accessible_agent_slugs: set[str],
) -> None:
    """Raise ValueError with a specific, admin-facing message on the first
    problem found. Called at save time so a broken workflow never reaches
    a real chat turn."""
    input_nodes = [n for n in definition.nodes if n.type == "input"]
    output_nodes = [n for n in definition.nodes if n.type == "output"]
    if len(input_nodes) != 1 or input_nodes[0].id != "input":
        raise ValueError("Workflow must have exactly one Input node, with id 'input'.")
    if len(output_nodes) != 1 or output_nodes[0].id != "output":
        raise ValueError("Workflow must have exactly one Output node, with id 'output'.")

    work_node_count = len([n for n in definition.nodes if n.type not in ("input", "output")])
    if work_node_count > MAX_WORKFLOW_NODES:
        raise ValueError(
            f"Workflow has {work_node_count} nodes, which exceeds the "
            f"limit of {MAX_WORKFLOW_NODES}."
        )

    node_ids = {n.id for n in definition.nodes}
    for edge in definition.edges:
        if edge.source not in node_ids:
            raise ValueError(f"Edge '{edge.id}' references unknown source node '{edge.source}'")
        if edge.target not in node_ids:
            raise ValueError(f"Edge '{edge.id}' references unknown target node '{edge.target}'")

    for node in definition.nodes:
        if node.type == "agent" and node.agent_slug not in accessible_agent_slugs:
            raise ValueError(f"Node '{node.id}' references unknown or inaccessible agent '{node.agent_slug}'")

    nodes_by_id = {n.id: n.model_dump() for n in definition.nodes}
    edges_as_dicts = [e.model_dump() for e in definition.edges]
    levels = topological_levels(nodes_by_id, edges_as_dicts)

    level_index = {node_id: i for i, level in enumerate(levels) for node_id in level}
    for node in definition.nodes:
        for inp in node.inputs:
            if not inp.source or inp.source.startswith("input."):
                continue
            ref_node_id = inp.source.split(".", 1)[0]
            if ref_node_id not in level_index:
                raise ValueError(
                    f"Node '{node.id}' input '{inp.name}' references '{inp.source}', "
                    f"but no node '{ref_node_id}' exists in this workflow."
                )
            if level_index[ref_node_id] >= level_index[node.id]:
                raise ValueError(
                    f"Node '{node.id}' input '{inp.name}' references '{inp.source}', "
                    f"but '{ref_node_id}' does not execute before it -- connect it with "
                    f"an edge (directly or indirectly) so it runs first."
                )
