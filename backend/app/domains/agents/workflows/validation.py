"""Shared DAG validation for agent workflows: used both to reject a bad
definition at save time (routers/workflows.py) and, as a defense-in-depth
backstop, to order execution (graph.py's _execute_workflow)."""

import re
from urllib.parse import urlsplit

from app.core.public_https import UnsafeEndpointError, validate_public_https_url
from app.core.workflow_http import DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS
from app.domains.agents.schemas.workflows import WorkflowDefinition

MAX_WORKFLOW_NODES = 15
MAX_WORKFLOWS_PER_AGENT = 10

# Matches a {{node.var}} template reference the same way graph.py's
# _render_template does, used for http/summarize config, which are
# rendered through that exact mechanism at execution time.
_TEMPLATE_REF = re.compile(r"\{\{\s*([\w]+(?:\.[\w]+)*)\s*\}\}")

# Matches a bare `node_id.field...` token anywhere in a JMESPath expression
# (transform outputs) or a direct reference string (output source). This is
# a heuristic over free form JMESPath text, so callers that use it must
# tolerate false-positive matches (numbers, function names) by checking the
# extracted id against known node ids before treating it as a real reference.
_BARE_REF = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)\b")


def _config_refs(node: dict) -> list[tuple[str, str, bool]]:
    """Every `node_id.field...` reference embedded in a node's active
    type-specific config -- the http/summarize {{node.var}} templates
    _render_template resolves, the output node's direct `source`, and the
    bare JMESPath paths a transform node's outputs evaluate against the
    full variables dict.

    Returns (field_label, reference, strict) tuples. `strict` marks
    references extracted from explicit, unambiguous fields (safe to raise
    "unknown node" on); non-strict references come from the JMESPath
    heuristic and are only checked when they happen to match a real node id,
    since arbitrary JMESPath text can contain false-positive matches."""
    node_type = node.get("type", "agent")
    refs: list[tuple[str, str, bool]] = []

    if node_type == "http":
        config = node.get("http_config") or {}
        fields = [("http_config.url", config.get("url")), ("http_config.body", config.get("body"))]
        fields += [(f"http_config.headers[{i}]", kv.get("value")) for i, kv in enumerate(config.get("headers", []))]
        fields += [
            (f"http_config.query_params[{i}]", kv.get("value")) for i, kv in enumerate(config.get("query_params", []))
        ]
        for label, text in fields:
            if text:
                refs += [(label, m.group(1), True) for m in _TEMPLATE_REF.finditer(text)]
    elif node_type == "summarize":
        config = node.get("summarize_config") or {}
        text = config.get("instructions") or ""
        refs += [("summarize_config.instructions", m.group(1), True) for m in _TEMPLATE_REF.finditer(text)]
    elif node_type == "ask_user":
        config = node.get("ask_user_config") or {}
        text = config.get("question") or ""
        refs += [("ask_user_config.question", m.group(1), True) for m in _TEMPLATE_REF.finditer(text)]
    elif node_type == "output":
        config = node.get("output_config") or {}
        source = config.get("source")
        if source:
            # Same polymorphic shape as node inputs: {{...}} templates and
            # bare node.var references carry refs to check; anything else is
            # literal text the output step returns verbatim.
            if "{{" in source:
                refs += [("output_config.source", m.group(1), True) for m in _TEMPLATE_REF.finditer(source)]
            elif _BARE_REF.fullmatch(source):
                refs.append(("output_config.source", source, True))
    elif node_type == "transform":
        config = node.get("transform_config") or {}
        for i, out in enumerate(config.get("outputs", [])):
            label = f"transform_config.outputs[{i}].path"
            path = out.get("path") or ""
            refs += [(label, m.group(1), False) for m in _BARE_REF.finditer(path)]

    return refs


def _declared_output_names(node: dict) -> set[str]:
    """The set of keys a node's step_values may actually contain once it
    runs -- i.e. every value a `condition.output` or a `{{node.var}}` /
    `source` reference could validly name. Always includes `output_var`
    (every node type's primary value, see graph.py's _execute_*_step
    functions); agent/http/transform nodes additionally expose each
    independently-computed declared output under its own name."""
    names = {node.get("output_var") or "output"}
    node_type = node.get("type", "agent")
    if node_type == "agent":
        names |= {o["name"] for o in node.get("outputs", []) if o.get("name")}
    elif node_type == "http":
        names |= {o["name"] for o in (node.get("http_config") or {}).get("outputs", []) if o.get("name")}
    elif node_type == "transform":
        names |= {o["name"] for o in (node.get("transform_config") or {}).get("outputs", []) if o.get("name")}
    return names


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
    definition: WorkflowDefinition,
    accessible_agent_slugs: set[str],
    accessible_tool_slugs: set[str] = frozenset(),
    max_http_timeout_seconds: float = DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS,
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
    nodes_by_id = {n.id: n.model_dump() for n in definition.nodes}
    for edge in definition.edges:
        if edge.source not in node_ids:
            raise ValueError(f"Edge '{edge.id}' references unknown source node '{edge.source}'")
        if edge.target not in node_ids:
            raise ValueError(f"Edge '{edge.id}' references unknown target node '{edge.target}'")
        if edge.condition is not None:
            valid_outputs = _declared_output_names(nodes_by_id[edge.source])
            if edge.condition.output not in valid_outputs:
                raise ValueError(
                    f"Edge '{edge.id}' condition tests output '{edge.condition.output}' on node "
                    f"'{edge.source}', but that node only produces {sorted(valid_outputs)} -- set "
                    f"condition.output to one of those, or it will always resolve empty and this "
                    f"branch will never fire."
                )

    for node in definition.nodes:
        if node.type == "agent":
            if node.agent_slug not in accessible_agent_slugs:
                raise ValueError(f"Node '{node.id}' references unknown or inaccessible agent '{node.agent_slug}'")
            if not (node.instructions or "").strip():
                raise ValueError(f"Node '{node.id}' is an agent step but has no instructions telling it what to do.")
        elif node.type == "tool":
            if node.tool_slug not in accessible_tool_slugs:
                raise ValueError(f"Node '{node.id}' references unknown or inaccessible tool '{node.tool_slug}'")
        elif node.type == "http":
            if node.http_config.timeout_seconds > max_http_timeout_seconds:
                raise ValueError(
                    f"Node '{node.id}' HTTP timeout exceeds this tenant's "
                    f"{max_http_timeout_seconds:g}-second limit."
                )
            url = (node.http_config.url or "").strip()
            if not url:
                raise ValueError(f"Node '{node.id}' is an HTTP step with no URL configured.")
            parsed = urlsplit(url)
            if "{{" in parsed.netloc:
                if not node.http_config.allowed_hosts:
                    raise ValueError(
                        f"Node '{node.id}' has a templated HTTP hostname; configure allowed_hosts."
                    )
            else:
                try:
                    validate_public_https_url(url, allowed_hosts=node.http_config.allowed_hosts or None)
                except UnsafeEndpointError as exc:
                    raise ValueError(f"Node '{node.id}' HTTP URL is unsafe: {exc}") from exc

    edges_as_dicts = [e.model_dump() for e in definition.edges]
    levels = topological_levels(nodes_by_id, edges_as_dicts)

    level_index = {node_id: i for i, level in enumerate(levels) for node_id in level}
    for node in definition.nodes:
        for inp in node.inputs:
            source = (inp.source or "").strip()
            if not source:
                raise ValueError(
                    f"Node '{node.id}' declares input '{inp.name}' but it isn't wired to a source -- "
                    f"connect it to the workflow input or an earlier node's output, or remove it."
                )
            if "{{" in source:
                inp_refs = [m.group(1) for m in _TEMPLATE_REF.finditer(source)]
            elif _BARE_REF.fullmatch(source):
                inp_refs = [source]
            else:
                inp_refs = []  # literal value, not a variable reference
            for ref in inp_refs:
                if ref.startswith("input."):
                    continue
                ref_node_id = ref.split(".", 1)[0]
                if ref_node_id not in level_index:
                    raise ValueError(
                        f"Node '{node.id}' input '{inp.name}' references '{ref}', "
                        f"but no node '{ref_node_id}' exists in this workflow."
                    )
                if level_index[ref_node_id] >= level_index[node.id]:
                    raise ValueError(
                        f"Node '{node.id}' input '{inp.name}' references '{ref}', "
                        f"but '{ref_node_id}' does not execute before it -- connect it with "
                        f"an edge (directly or indirectly) so it runs first."
                    )

        for field_label, ref, strict in _config_refs(nodes_by_id[node.id]):
            if ref.startswith("input."):
                continue
            ref_node_id = ref.split(".", 1)[0]
            if ref_node_id not in level_index:
                if not strict:
                    continue
                raise ValueError(
                    f"Node '{node.id}' {field_label} references '{ref}', "
                    f"but no node '{ref_node_id}' exists in this workflow."
                )
            if level_index[ref_node_id] >= level_index[node.id]:
                raise ValueError(
                    f"Node '{node.id}' {field_label} references '{ref}', "
                    f"but '{ref_node_id}' does not execute before it -- connect it with "
                    f"an edge (directly or indirectly) so it runs first."
                )
