"""The workflow execution engine: runs an admin-defined multi-step workflow
(http / transform / agent / tool / output / summarize steps) and persists the
run.

Split out of graph.py, which had grown to hold three unrelated concerns. This
module is the executor; workflow_validation.py validates the definitions it
runs, and routers/workflows.py exposes them over HTTP."""

import asyncio
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
import jmespath
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool
from pydantic import Field as PydanticField, create_model

from app.core.public_https import (
    PublicHTTPSAsyncTransport,
    UnsafeEndpointError,
    validate_public_https_url,
)
from app.core.tracing import llm_callbacks
from app.core.workflow_http import (
    DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS,
    MAX_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS,
)
from app.domains.agents.background import spawn_background
from app.domains.agents.graph.content import as_text, strip_json_fence
from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.requests import require_complete_response, stage_request_options
from app.domains.agents.tools.registry import TOOL_REGISTRY
from app.core.execution_context import current_context, record_usage_from_context

logger = logging.getLogger(__name__)

_HTTP_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class _WorkflowHttpError(ValueError):
    """An HTTP-step failure carrying safe operational audit metadata."""

    def __init__(self, message: str, *, audit: dict | None = None) -> None:
        super().__init__(message)
        self.http_audit = audit


def make_workflow_tool(
    agent_slug: str,
    workflow_row: dict,
    registry: dict[str, AgentSpec],
    settings_map: dict[str, dict],
) -> StructuredTool:
    """Build a LangChain tool that runs one workflow. Unlike the static
    tools in TOOL_REGISTRY, this is generated dynamically per workflow --
    its name, description, and argument schema all come from the
    workflow's own stored definition, not a fixed Python function
    signature. `run_` prefixes the tool name so it can never collide with
    a static TOOL_REGISTRY entry, since workflow slugs are already
    unique per agent."""
    definition = _synthesize_input_output_nodes(workflow_row["definition"])
    input_node = next(n for n in definition["nodes"] if n["id"] == "input")
    input_fields = {
        f["name"]: (str, PydanticField(description=f.get("description") or f["name"]))
        for f in input_node["input_config"]["fields"]
    }
    args_model = create_model(f"{workflow_row['slug']}_args", **input_fields)

    async def _run(**kwargs: str) -> tuple[str, dict]:
        result = await _execute_workflow(
            workflow_def=definition,
            user_message="",
            registry=registry,
            settings_map=settings_map,
            input_values=kwargs,
        )
        if result.status == "completed":
            skipped_steps = [
                {"node_id": s["node_id"], "label": s["label"], "reason": s["reason"]}
                for s in result.step_trace if s["status"] != "ok"
            ]
            spawn_background(_persist_workflow_run_result(agent_slug, workflow_row["slug"], skipped_steps))
        artifact = {
            "workflow_slug": workflow_row["slug"],
            "workflow_name": workflow_row.get("name") or workflow_row["slug"],
            "output": result.output,
            "steps": result.step_trace,
            "status": result.status,
            "paused_at_node_id": result.paused_at_node_id,
            "pending_question": result.pending_question,
            "variables": result.variables,
            "skipped_node_ids": result.skipped_node_ids,
        }
        return result.output, artifact

    return StructuredTool.from_function(
        coroutine=_run,
        name=workflow_row.get("tool_slug") or f"run_{workflow_row['slug']}",
        description=workflow_row.get("trigger_description") or workflow_row.get("description") or "",
        args_schema=args_model,
        response_format="content_and_artifact",
    )
def _render_template(template: str, variables: dict) -> str:
    """Render {{path.to.var}} placeholders in a template string."""
    def _resolve(path: str) -> str:
        parts = path.split(".")
        val = variables
        for p in parts:
            if isinstance(val, dict) and p in val:
                val = val[p]
            else:
                return ""
        return str(val) if val is not None else ""

    pattern = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
    return pattern.sub(lambda m: _resolve(m.group(1)), template)
_BARE_SOURCE_REF = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+")


def _resolve_source_expression(source: str | None, variables: dict) -> str:
    """Resolve an input source to a string. A bare node.path reference
    resolves to that variable; a string containing {{...}} renders as a
    template (same mechanism as http/summarize configs); anything else is
    literal text, so a tool input can be a fixed value typed by the user."""
    if not source:
        return ""
    source = source.strip()
    if "{{" in source:
        return _render_template(source, variables)
    if _BARE_SOURCE_REF.fullmatch(source):
        return _render_template(f"{{{{{source}}}}}", variables)
    return source
def _condition_matches(operator: str, actual: str, expected: str | None) -> bool:
    a = (actual or "").strip().lower()
    if operator == "is_empty":
        return a == ""
    if operator == "is_not_empty":
        return a != ""
    e = (expected or "").strip().lower()
    if operator == "equals":
        return a == e
    if operator == "not_equals":
        return a != e
    if operator == "contains":
        return e in a
    if operator == "not_contains":
        return e not in a
    return False
def _eval_condition(condition: dict | None, source_id: str, variables: dict) -> bool:
    if condition is None:
        return True
    actual = _resolve_source_expression(f"{source_id}.{condition.get('output', 'output')}", variables)
    return _condition_matches(condition["operator"], actual, condition.get("value"))
def _describe_condition(condition: dict) -> str:
    op = condition.get("operator")
    val = condition.get("value")
    descriptions = {
        "equals": f"output does not equal '{val}'",
        "not_equals": f"output equals '{val}'",
        "contains": f"output does not contain '{val}'",
        "not_contains": f"output contains '{val}'",
        "is_empty": "output is not empty",
        "is_not_empty": "output is empty",
    }
    return descriptions.get(op, op or "")
def _skip_reason(incoming: list[dict], skipped: set[str], nodes: dict, variables: dict) -> str:
    if all(e["source"] in skipped for e in incoming):
        upstream = nodes[incoming[0]["source"]].get("label") or incoming[0]["source"]
        return f"upstream step '{upstream}' was skipped"
    for e in incoming:
        cond = e.get("condition")
        if cond and e["source"] not in skipped and not _eval_condition(cond, e["source"], variables):
            src_label = nodes[e["source"]].get("label") or e["source"]
            return f"condition on edge from '{src_label}' not met ({_describe_condition(cond)})"
    return "no incoming path was satisfied"
def _build_step_prompt(node_def: dict, variables: dict, step_id: str) -> str:
    """Build the user-facing prompt for a workflow step."""
    node_type = node_def.get("type", "agent")
    if node_type == "http":
        config = node_def.get("http_config") or {}
        method = config.get("method", "GET")
        url = _render_template(config.get("url", ""), variables)
        # A workflow trace is an operational record, not a request dump. URL
        # query values can be sensitive, so record only method and hostname.
        return f"{method} {urlsplit(url).hostname or '[invalid host]'}"
    if node_type == "tool":
        return f"Tool: {node_def.get('tool_slug', '')}"
    if node_type == "transform":
        config = node_def.get("transform_config") or {}
        names = ", ".join(o["name"] for o in config.get("outputs", []))
        return f"Transform: {names}" if names else "Transform"
    if node_type == "input":
        return "Workflow input"
    if node_type == "output":
        config = node_def.get("output_config") or {}
        return f"Return {config.get('source', '')}"
    if node_type == "summarize":
        config = node_def.get("summarize_config") or {}
        return _render_template(config.get("instructions", ""), variables)

    prompt_template = node_def.get("prompt_template")
    if prompt_template:
        return _render_template(str(prompt_template), variables)

    label = node_def.get("label") or step_id
    instructions = str(node_def.get("instructions") or "").strip()
    inputs = node_def.get("inputs") or []
    outputs = node_def.get("outputs") or []
    output_var = node_def.get("output_var", "output")

    lines: list[str] = [f"You are executing the workflow step '{label}'."]
    if instructions:
        lines.append(f"Instructions:\n{_render_template(instructions, variables)}")

    if inputs:
        input_lines = []
        for item in inputs:
            name = str(item.get("name") or "input")
            source = item.get("source") or f"input.{name}"
            value = _resolve_source_expression(source, variables)
            desc = str(item.get("description") or "").strip()
            line = f"- {name}: {value}"
            if desc:
                line += f" ({desc})"
            input_lines.append(line)
        lines.append("Inputs:\n" + "\n".join(input_lines))

    if outputs:
        output_lines = []
        for item in outputs:
            name = str(item.get("name") or "output")
            desc = str(item.get("description") or "").strip()
            line = f"- {name}"
            if desc:
                line += f" ({desc})"
            output_lines.append(line)
        lines.append("Expected outputs:\n" + "\n".join(output_lines))
    else:
        lines.append(f"Expected output: {output_var}")

    if outputs and node_def.get("response_format") == "json":
        keys = ", ".join(str(item.get("name") or "output") for item in outputs)
        lines.append(
            f"Respond with ONLY a single JSON object with exactly these keys: {keys}. "
            f"No prose, no markdown fence, no text before or after the JSON."
        )
    else:
        lines.append("Respond with the most useful result for this step.")
    return "\n\n".join(lines)
async def _resolve_http_secret(secret_slug: str) -> dict:
    """Look up an existing Secret by slug, scoped to the current tenant, and
    return its decrypted credentials. Opens its own short-lived session
    rather than threading a `db` parameter through _execute_workflow, which
    is called both from a request-scoped router (test-run) and from deep
    inside a LangGraph node closure with no db session in scope (production
    chat-triggered runs) -- mirrors _persist_workflow_run_result's identical
    pattern below."""
    from sqlalchemy import select

    from app.core.tenant_context import get_current_tenant
    from app.db.session import tenant_scoped_session
    from app.domains.connectors.services.credentials import decrypt_credentials
    from app.models import Secret

    tenant_id = get_current_tenant()
    async with tenant_scoped_session() as session:
        secret = await session.scalar(
            select(Secret).where(Secret.slug == secret_slug, Secret.tenant_id == tenant_id)
        )
        if secret is None:
            raise ValueError(f"HTTP step: secret '{secret_slug}' not found")
        return decrypt_credentials(secret.credentials_encrypted)
async def _apply_http_auth(auth: dict, headers: dict, params: dict) -> None:
    """Resolve `auth` (a WorkflowHttpAuth dict) and inject the resulting
    header/query-param directly into `headers`/`params`. The decrypted
    secret value lives only in this function's locals -- never returned,
    never assigned into `variables` or a trace field."""
    auth_type = auth.get("type", "none")
    if auth_type == "none":
        return

    secret_slug = auth.get("secret_slug")
    creds = await _resolve_http_secret(secret_slug)

    if auth_type == "api_key_header":
        value = creds.get("value")
        if not value:
            raise ValueError(f"HTTP step: secret '{secret_slug}' has no 'value' field")
        headers[auth.get("header_name") or "X-API-Key"] = value
    elif auth_type == "api_key_query":
        value = creds.get("value")
        if not value:
            raise ValueError(f"HTTP step: secret '{secret_slug}' has no 'value' field")
        params[auth.get("param_name") or "api_key"] = value
    elif auth_type == "bearer":
        token = creds.get("token")
        if not token:
            raise ValueError(f"HTTP step: secret '{secret_slug}' has no 'token' field")
        headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "basic":
        import base64
        username, password = creds.get("username"), creds.get("password")
        if not username or not password:
            raise ValueError(f"HTTP step: secret '{secret_slug}' is missing 'username'/'password'")
        encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
        headers["Authorization"] = f"Basic {encoded}"
async def _execute_http_step(node_def: dict, variables: dict) -> dict:
    """Execute an HTTP-request workflow step and return its step_values.
    Raises on any failure (SSRF-blocked URL, timeout, oversized response,
    auth failure) -- the caller (_run_traced) isolates this per-step."""
    config = node_def.get("http_config") or {}
    method = config.get("method", "GET").upper()
    url = _render_template(config["url"], variables)
    try:
        hostname = validate_public_https_url(url, allowed_hosts=config.get("allowed_hosts") or None)
    except UnsafeEndpointError as exc:
        raise ValueError(f"HTTP step: {exc}") from exc

    headers = {kv["name"]: _render_template(kv["value"], variables) for kv in config.get("headers", [])}
    params = {kv["name"]: _render_template(kv["value"], variables) for kv in config.get("query_params", [])}

    body_type = config.get("body_type", "none")
    body_text = _render_template(config["body"], variables) if config.get("body") else None
    json_body = json.loads(body_text) if body_type == "json" and body_text else None
    content = body_text.encode() if body_type == "text" and body_text else None

    await _apply_http_auth(config.get("auth") or {"type": "none"}, headers, params)

    requested_timeout = float(config.get("timeout_seconds", 30.0))
    timeout_limit = await _get_workflow_http_timeout_limit()
    # Persisted definitions can outlive a tenant entitlement. Clamp here as
    # the final defense in depth, even though save/publish validation rejects
    # a value beyond the current tenant limit.
    timeout = max(0.1, min(requested_timeout, timeout_limit))

    started_at = time.monotonic()
    async with httpx.AsyncClient(
        transport=PublicHTTPSAsyncTransport(hostname),
        timeout=timeout,
        follow_redirects=False,
    ) as client:
        async with client.stream(
            method, url, headers=headers, params=params, json=json_body, content=content,
        ) as response:
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > _HTTP_MAX_RESPONSE_BYTES:
                    raise ValueError(f"HTTP step: response exceeded {_HTTP_MAX_RESPONSE_BYTES} byte cap")
                chunks.append(chunk)
            status = response.status_code
            raw = b"".join(chunks)
            encoding = response.encoding or "utf-8"

    duration_ms = round((time.monotonic() - started_at) * 1000, 1)
    audit = {
        "host": hostname,
        "method": method,
        "status": status,
        "duration_ms": duration_ms,
        "size_bytes": len(raw),
    }
    logger.info(
        "Workflow HTTP host=%s method=%s status=%d duration_ms=%.1f size_bytes=%d",
        hostname, method, status, duration_ms, len(raw),
    )
    if 300 <= status < 400:
        raise _WorkflowHttpError("HTTP step: redirects are not allowed", audit=audit)

    body_out = raw.decode(encoding, errors="replace")
    try:
        parsed_json = json.loads(body_out)
    except (json.JSONDecodeError, ValueError):
        parsed_json = None

    output_var = node_def.get("output_var", "output")
    fields: dict = {"status": status, "body": body_out}
    if parsed_json is not None:
        fields["json"] = parsed_json

    extracted: dict = {}
    for out in config.get("outputs", []):
        extracted[out["name"]] = (
            jmespath.search(out["path"], parsed_json) if parsed_json is not None else None
        )

    primary = extracted.get(output_var, fields.get(output_var, body_out))
    return {output_var: primary, **fields, **extracted, "outputs": extracted, "_http_audit": audit}


async def _get_workflow_http_timeout_limit() -> float:
    """Resolve the current tenant entitlement for an outbound HTTP step.

    Workflow execution can originate from a request, a graph tool call, or a
    resumed background run, so it deliberately opens the same short-lived
    tenant-scoped session pattern used for workflow secrets. Failure falls
    back to the conservative default rather than granting extra time.
    """
    try:
        from app.core.tenant_context import get_current_tenant
        from app.core.tenant_settings_cache import get_tenant_runtime
        from app.db.session import tenant_scoped_session

        tenant_id = get_current_tenant()
        async with tenant_scoped_session() as session:
            runtime = await get_tenant_runtime(session, tenant_id)
        return max(
            DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS,
            min(runtime.workflow_http_timeout_max_seconds, MAX_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS),
        )
    except Exception:
        logger.warning("Could not resolve workflow HTTP timeout entitlement; using default")
        return DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS
def _execute_transform_step(node_def: dict, variables: dict) -> dict:
    """Execute a Transform workflow step: pure JSON reshaping via JMESPath
    against the full `variables` dict (every prior node's output plus
    `input`). A JMESPath error on one output leaves that output as None
    without failing the step; only a step where every output fails raises."""
    config = node_def.get("transform_config") or {}
    output_var = node_def.get("output_var", "output")
    declared = config.get("outputs", [])

    extracted: dict = {}
    failures = 0
    for out in declared:
        try:
            extracted[out["name"]] = jmespath.search(out["path"], variables)
        except Exception:
            extracted[out["name"]] = None
            failures += 1

    if declared and failures == len(declared):
        raise ValueError("Transform step: every declared output failed to evaluate")

    if output_var in extracted:
        primary = extracted[output_var]
    else:
        primary = next(iter(extracted.values()), None)

    return {output_var: primary, **extracted, "outputs": extracted}
async def _execute_agent_step(
    node_def: dict,
    variables: dict,
    step_id: str,
    step_graph,
) -> dict:
    """Execute a single agent-invocation workflow node through the real
    per-agent execution path (tools, retrieval, skills) and return its
    step_values.

    step_graph is a compiled, checkpointer=None LangGraph built once per
    workflow run (see _execute_workflow) -- reusing the exact same
    router/agent/tools wiring a normal chat turn uses, entered via the
    `forced_agent` state field so the router short-circuits straight to
    this node's agent without re-running LLM-based routing.
    """
    agent_slug = node_def["agent_slug"]
    inputs = node_def.get("inputs") or []
    outputs = node_def.get("outputs") or []
    output_var = node_def.get("output_var", "output")

    rendered = _build_step_prompt(node_def, variables, step_id)
    logger.info("Workflow step=%s agent=%s prompt_len=%d", step_id, agent_slug, len(rendered))

    ctx = current_context()
    project_state = {}
    if ctx and ctx.tenant_id and ctx.user_id and ctx.conversation_id:
        from sqlalchemy import select
        from app.db.session import tenant_scoped_session
        from app.models import Conversation
        from app.domains.chat.services.projects import build_project_context

        async with tenant_scoped_session() as session:
            conversation = await session.scalar(select(Conversation).where(
                Conversation.id == uuid.UUID(str(ctx.conversation_id)),
                Conversation.user_id == uuid.UUID(str(ctx.user_id)),
                Conversation.tenant_id == uuid.UUID(str(ctx.tenant_id)),
            ))
            if conversation is not None:
                project = await build_project_context(session, conversation, rendered)
                project_state = {
                    "project_context": project.context,
                    "project_file_context": project.file_context,
                    "memory_disabled": bool(project.context),
                    "pending_attachments": [
                        {"id": str(item.id), "filename": item.filename,
                         "s3_bucket": item.s3_bucket, "s3_key": item.s3_key}
                        for item in project.attachments
                        if item.filename.lower().endswith((".csv", ".xlsx", ".xls"))
                    ],
                }
    result_state = await step_graph.ainvoke(
        {
            **project_state,
            "messages": [HumanMessage(content=rendered)],
            "forced_agent": agent_slug,
            "mode": "auto",
            "step_count": 0,
            "user_id": ctx.user_id if ctx else None,
            "conversation_id": ctx.conversation_id if ctx else None,
        },
        config={"configurable": {"thread_id": str(uuid.uuid4())}, "callbacks": llm_callbacks()},
    )
    result_text = result_state.get("response_text") or "[Error: step produced no response]"

    step_values: dict = {output_var: result_text}
    resolved_inputs: dict[str, str] = {}
    for item in inputs:
        name = str(item.get("name") or "input")
        source = item.get("source") or f"input.{name}"
        resolved_inputs[name] = _resolve_source_expression(source, variables)
    if resolved_inputs:
        step_values["inputs"] = resolved_inputs

    if node_def.get("response_format") == "json" and outputs:
        resolved_outputs = _extract_json_outputs(result_text, outputs)
    else:
        # No structured extraction requested: every declared output is the
        # identical raw response text, same as `output_var`.
        resolved_outputs = {str(item.get("name") or "output"): result_text for item in outputs}
    step_values.update(resolved_outputs)
    step_values["outputs"] = resolved_outputs

    logger.info("Workflow step=%s output_len=%d", step_id, len(result_text))
    return step_values
def _extract_json_outputs(result_text: str, outputs: list[dict]) -> dict:
    """Parse an agent step's raw response as JSON (response_format=json)
    and independently JMESPath-extract each declared output -- the same
    per-field mechanism _execute_transform_step uses against its `path`,
    so declaring outputs: [summary, risk_level] yields two real,
    independently-computed values instead of the same text aliased twice.

    A single output's extraction failure (bad path, missing key) leaves
    that output None without failing the step; only a response that's
    unparseable JSON, or where every declared output fails, raises."""
    try:
        parsed = json.loads(strip_json_fence(result_text))
    except Exception:
        parsed = None

    extracted: dict = {}
    failures = 0
    for item in outputs:
        name = str(item.get("name") or "output")
        path = item.get("path") or name
        try:
            if parsed is None:
                raise ValueError("response was not valid JSON")
            extracted[name] = jmespath.search(path, parsed)
        except Exception:
            extracted[name] = None
            failures += 1

    if failures == len(outputs):
        raise ValueError(
            "Agent step: response_format=json but the response wasn't valid JSON, or no "
            "declared output could be extracted from it"
        )
    return extracted
async def _execute_output_step(node_def: dict, variables: dict) -> dict:
    """Execute the workflow's single Output node: it does no computation of
    its own, just resolves the "node_id.var" reference named by `source`
    -- same mechanism WorkflowInput.source already uses. To compose or
    summarize several upstream outputs, wire a transform or summarize node
    upstream and point `source` at it."""
    config = node_def.get("output_config") or {}
    return {"output": _resolve_source_expression(config.get("source"), variables)}
async def _execute_summarize_step(node_def: dict, variables: dict) -> dict:
    """Execute a "summarize" workflow node: a single lightweight LLM call
    using the same internal-model primitives as other infra LLM calls (RAG
    query expansion, routing) -- no tool binding, no agent persona, unlike
    _execute_agent_step."""
    config = node_def.get("summarize_config") or {}
    rendered = _render_template(config.get("instructions", ""), variables)
    resolved_model = await resolve_internal_model()
    llm = get_chat_model(resolved_model, temperature=0.3)
    messages = [HumanMessage(content=rendered)]
    options = await stage_request_options(resolved_model, llm, messages, stage="compression", output_limit=4096)
    response = await llm.ainvoke(messages, config={"callbacks": llm_callbacks()}, **options)
    record_usage_from_context(response, resolved_model)
    require_complete_response(response)
    return {"output": as_text(getattr(response, "content", response))}
def _jinja_template_to_jmespath(template: str) -> str | None:
    """Convert a Jinja template string to a JMESPath expression."""
    pattern = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
    parts: list[str] = []
    pos = 0
    for m in pattern.finditer(template):
        if m.start() > pos:
            parts.append(f"`{json.dumps(template[pos:m.start()])}`")
        parts.append(f'not_null({m.group(1)}, `""`)')
        pos = m.end()
    if pos < len(template):
        parts.append(f"`{json.dumps(template[pos:])}`")

    if len(parts) == 1 and not parts[0].startswith("`"):
        return None
    if not parts:
        parts = [f"`{json.dumps(template)}`"]
    return f"join('', [{', '.join(parts)}])"
def _synthesize_input_output_nodes(workflow_def: dict) -> dict:
    """
    Upgrade a pre-Input/Output-node definition (input_schema + output
    template string) to the current shape, in memory, so a workflow that's
    never been resaved through the editor keeps executing identically to
    before. Mirrors the TypeScript synthesis in
    frontend/src/pages/admin/agents/workflowYaml.ts keep both in sync.
    A no-op (returns workflow_def unchanged) once both nodes are present.
    """
    nodes = list(workflow_def.get("nodes", []))
    node_ids = {n["id"] for n in nodes}
    if "input" in node_ids and "output" in node_ids:
        return workflow_def

    from app.domains.agents.workflows.validation import topological_levels

    edges = list(workflow_def.get("edges", []))

    if "input" not in node_ids:
        nodes = [{
            "id": "input", "type": "input",
            "input_config": {"fields": workflow_def.get("input_schema", [])},
        }, *nodes]

    if "output" not in node_ids:
        real_nodes = {n["id"]: n for n in nodes if n["id"] != "input"}
        template = workflow_def.get("output") or ""
        if not template:
            levels = topological_levels(real_nodes, edges)
            last_level = levels[-1] if levels else []
            template = "\n\n".join(
                f"{{{{{sid}.{real_nodes[sid].get('output_var', 'output')}}}}}" for sid in last_level
            )
        sources_with_outgoing = {e["source"] for e in edges}
        leaf_ids = [sid for sid in real_nodes if sid not in sources_with_outgoing]

        jmespath_expr = _jinja_template_to_jmespath(template)
        if jmespath_expr is None:
            single_match = re.fullmatch(r"\{\{\s*([\w.]+)\s*\}\}", template)
            source = single_match.group(1) if single_match else ""
            new_nodes = [{"id": "output", "type": "output", "output_config": {"source": source}}]
            new_edges = [
                {"id": f"e_synth_{sid}_output", "source": sid, "target": "output"} for sid in leaf_ids
            ]
        else:
            new_nodes = [
                {
                    "id": "output_compose", "type": "transform",
                    "transform_config": {"outputs": [{"name": "result", "path": jmespath_expr}]},
                    "output_var": "result",
                },
                {"id": "output", "type": "output", "output_config": {"source": "output_compose.result"}},
            ]
            new_edges = [
                *({"id": f"e_synth_{sid}_compose", "source": sid, "target": "output_compose"} for sid in leaf_ids),
                {"id": "e_synth_compose_output", "source": "output_compose", "target": "output"},
            ]

        nodes = [*nodes, *new_nodes]
        edges = [*edges, *new_edges]

    return {**workflow_def, "nodes": nodes, "edges": edges}
@dataclass
class WorkflowExecutionResult:
    """Result of a workflow DAG run. "paused" means an ask_user node was
    reached with no answer yet -- variables/skipped_node_ids are the
    resume-only state a caller persists into WorkflowPausedRun; never
    return these to the frontend. pending_question is the safe subset
    (question/answer_type/options) a caller may show the user."""
    status: Literal["completed", "paused"]
    output: str = ""
    step_trace: list[dict] = field(default_factory=list)
    paused_at_node_id: str | None = None
    pending_question: dict | None = None
    variables: dict | None = None
    skipped_node_ids: list[str] | None = None
async def _execute_tool_step(node_def: dict, variables: dict, settings_map: dict[str, dict]) -> dict:
    tool_slug = node_def.get("tool_slug")
    catalog = next(
        (cfg.get("tool_definitions", {}) for cfg in settings_map.values() if tool_slug in cfg.get("tool_definitions", {})),
        {},
    )
    definition = catalog.get(tool_slug, {})
    handler_key = definition.get("handler_key", tool_slug)
    ctx = current_context()
    extension_policy = (settings_map.get(ctx.agent_slug, {}) if ctx else {}).get('extension_policy') or {}
    if handler_key in extension_policy.get('deny_handlers', []):
        raise ValueError(f"Tool handler '{handler_key}' is denied by the agent extension policy")
    inputs = node_def.get("inputs") or []
    args = {
        str(item.get("name") or "input"): _resolve_source_expression(item.get("source") or f"input.{item.get('name')}", variables)
        for item in inputs
    }
    # A declared input_schema is the tool's argument contract: drop inputs
    # the tool does not declare (e.g. stale generic rows left over from
    # before the schema existed) so they can't fail args validation.
    declared_args = {
        str(field.get("name"))
        for field in (definition.get("input_schema") or {}).get("fields", [])
        if isinstance(field, dict) and field.get("name")
    }
    if declared_args:
        args = {name: value for name, value in args.items() if name in declared_args}

    from app.domains.agents.tools.connector import build_connector_bound_tools

    built = build_connector_bound_tools(tool_slug, definition)
    if built is not None:
        tool = next(
            (t for t in built if t.name in (tool_slug, tool_slug.replace("-", "_"))),
            built[0],
        )
    else:
        tool = TOOL_REGISTRY.get(handler_key)
        if tool is None:
            raise ValueError(f"Tool handler '{handler_key}' is not registered")
        if tool_slug != handler_key:
            tool = tool.model_copy(update={"name": tool_slug, "description": definition.get("description") or tool.description})

    if handler_key == "mcp_tool":
        # Workflow literal values may arrive as JSON text; decode them per the
        # imported schema's declared property types. Chat paths stay strict.
        from app.domains.agents.tools.mcp import coerce_mcp_workflow_arguments

        args = coerce_mcp_workflow_arguments(
            (definition.get("input_schema") or {}).get("json_schema") or {},
            args,
        )

    result = await tool.ainvoke(args)
    text = str(getattr(result, "content", result))
    output_var = node_def.get("output_var", "output")
    resolved_outputs: dict[str, Any] = {}
    parsed: Any = None
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        pass
    for output in node_def.get("outputs") or []:
        name = str(output.get("name") or "output")
        path = output.get("path") or name
        resolved_outputs[name] = jmespath.search(path, parsed) if parsed is not None else text
    primary = resolved_outputs.get(output_var, parsed if parsed is not None else text)
    return {output_var: primary, **resolved_outputs, "outputs": resolved_outputs, "result": text}
async def _execute_single_step(
    node_def: dict,
    variables: dict,
    step_id: str,
    step_graph,
    settings_map: dict[str, dict],
) -> tuple[str, dict]:
    """Dispatch a workflow node to its type-specific executor and return
    (step_id, step_values). step_graph is only used by the agent path."""
    ctx = current_context()
    if ctx and ctx.agent_slug in settings_map:
        from app.domains.agents.services.live_access import require_live_access
        await require_live_access(
            {"user_id": ctx.user_id, "conversation_id": ctx.conversation_id},
            ctx.agent_slug, settings_map[ctx.agent_slug],
        )
    node_type = node_def.get("type", "agent")
    if node_type == "http":
        step_values = await _execute_http_step(node_def, variables)
    elif node_type == "tool":
        step_values = await _execute_tool_step(node_def, variables, settings_map)
    elif node_type == "transform":
        step_values = _execute_transform_step(node_def, variables)
    elif node_type == "input":
        step_values = {}
    elif node_type == "output":
        step_values = await _execute_output_step(node_def, variables)
    elif node_type == "summarize":
        step_values = await _execute_summarize_step(node_def, variables)
    elif node_type == "ask_user":
        step_values = variables.get(step_id) or {}
    else:
        step_values = await _execute_agent_step(node_def, variables, step_id, step_graph)
    return step_id, step_values
async def _execute_workflow(
    workflow_def: dict,
    user_message: str,
    registry: dict[str, AgentSpec],
    settings_map: dict[str, dict],
    input_values: dict[str, str] | None = None,
    resume_variables: dict | None = None,
    resume_skipped: set[str] | None = None,
) -> WorkflowExecutionResult:
    """Execute a workflow DAG, running independent nodes in parallel."""
    from app.domains.agents.workflows.validation import topological_levels

    workflow_def = _synthesize_input_output_nodes(workflow_def)

    nodes = {n["id"]: n for n in workflow_def.get("nodes", [])}
    edges = workflow_def.get("edges", [])
    input_schema = nodes.get("input", {}).get("input_config", {}).get("fields", [])

    levels = topological_levels(nodes, edges)

    edges_by_target: dict[str, list[dict]] = {}
    for e in edges:
        edges_by_target.setdefault(e["target"], []).append(e)

    if resume_variables is not None:
        variables: dict = resume_variables
        skipped: set[str] = set(resume_skipped or set())
        completed: set[str] = set(resume_variables.keys())
    else:
        variables = {"input": {}}
        if input_values:
            variables["input"] = dict(input_values)
        else:
            if user_message:
                variables["input"]["query"] = user_message
            if input_schema and user_message:
                variables["input"][input_schema[0]["name"]] = user_message
                for entry in input_schema[1:]:
                    variables["input"].setdefault(entry["name"], "")
        skipped = set()
        completed = set()

    # Deferred: build_graph lives in graph.py, which imports make_workflow_tool
    # from this module. A module-level import here would be circular.
    from app.domains.agents.graph.builder import build_graph

    step_graph = build_graph(checkpointer=None, agent_registry=registry, agent_settings=settings_map, workflows={})

    step_trace: list[dict] = []

    async def _run_traced(sid: str) -> tuple[str, bool, dict | None, str | None, float, dict | None]:
        t0 = time.monotonic()
        try:
            _, step_values = await _execute_single_step(nodes[sid], variables, sid, step_graph, settings_map)
            return sid, True, step_values, None, time.monotonic() - t0, None
        except Exception as exc:
            logger.exception("Workflow step=%s failed", sid)
            return (
                sid,
                False,
                None,
                str(exc),
                time.monotonic() - t0,
                getattr(exc, "http_audit", None),
            )

    for level in levels:
        runnable_ids: list[str] = []
        pending_ask_user_id: str | None = None
        for sid in sorted(level):
            node_type = nodes[sid].get("type")
            if sid in skipped:
                continue
            if sid in completed:
                if node_type == "ask_user":
                    runnable_ids.append(sid)
                continue

            incoming = edges_by_target.get(sid, [])
            satisfied = not incoming or any(
                e["source"] not in skipped and _eval_condition(e.get("condition"), e["source"], variables)
                for e in incoming
            )
            if not satisfied:
                skipped.add(sid)
                step_trace.append({
                    "node_id": sid,
                    "label": nodes[sid].get("label") or sid,
                    "status": "skipped",
                    "prompt": None,
                    "output": None,
                    "reason": _skip_reason(incoming, skipped, nodes, variables),
                    "duration_ms": 0.0,
                })
                continue

            if node_type == "ask_user":
                if pending_ask_user_id is None:
                    pending_ask_user_id = sid
                continue

            runnable_ids.append(sid)

        prompts = {sid: _build_step_prompt(nodes[sid], variables, sid) for sid in runnable_ids}
        results = await asyncio.gather(*[_run_traced(sid) for sid in runnable_ids])
        for sid, ok, step_values, error, elapsed, failed_http_audit in results:
            label = nodes[sid].get("label") or sid
            if ok:
                completed.add(sid)
                if nodes[sid].get("type") == "input":
                    raw_output = json.dumps(variables.get("input") or {})
                else:
                    variables[sid] = step_values
                    output_var = nodes[sid].get("output_var", "output")
                    raw_output = step_values.get(output_var)
                step_trace.append({
                    "node_id": sid, "label": label, "status": "ok",
                    "prompt": prompts[sid],
                    "output": raw_output if raw_output is None or isinstance(raw_output, str) else str(raw_output),
                    "reason": None,
                    "duration_ms": round(elapsed * 1000, 1),
                    "http": step_values.get("_http_audit") if nodes[sid].get("type") == "http" else None,
                })
            else:
                skipped.add(sid)
                step_trace.append({
                    "node_id": sid, "label": label, "status": "failed",
                    "prompt": prompts[sid], "output": None, "reason": f"step failed: {error}",
                    "http": failed_http_audit,
                    "duration_ms": round(elapsed * 1000, 1),
                })

        if pending_ask_user_id:
            node = nodes[pending_ask_user_id]
            cfg = node.get("ask_user_config") or {}
            return WorkflowExecutionResult(
                status="paused",
                paused_at_node_id=pending_ask_user_id,
                pending_question={
                    "question": _render_template(cfg.get("question") or "", variables),
                    "answer_type": cfg.get("answer_type", "text"),
                    "options": cfg.get("options"),
                },
                variables=variables,
                skipped_node_ids=list(skipped),
                step_trace=step_trace,
            )

    output_values = variables.get("output", {})
    return WorkflowExecutionResult(
        status="completed", output=output_values.get("output", ""), step_trace=step_trace,
        variables=variables,
    )
async def resume_workflow_run(
    paused_run,
    answer: str,
    workflow_def: dict,
    registry: dict[str, AgentSpec],
    settings_map: dict[str, dict],
) -> WorkflowExecutionResult:
    """Resume a paused workflow run with the user's answer, re-entering
    _execute_workflow's level loop from exactly where it left off. May
    itself return status="paused" again if the DAG hits another ask_user
    node -- callers must handle that recursively, not assume completion.

    paused_run is a WorkflowPausedRun row (typed loosely here, matching
    this module's existing convention of deferring `app.models` imports to
    call sites rather than importing them at module level).
    """
    variables = dict(paused_run.variables)
    variables[paused_run.paused_at_node_id] = {"output": answer}
    return await _execute_workflow(
        workflow_def=workflow_def, user_message="", registry=registry, settings_map=settings_map,
        resume_variables=variables, resume_skipped=set(paused_run.skipped_node_ids or []),
    )
async def _create_pending_question_records(
    conversation_id: str, agent_workflow_slug: str, artifact: dict, agent_slug: str | None = None,
) -> tuple[str, dict | None]:
    """Persist the paused-run resume state (WorkflowPausedRun) and the
    chat-visible question card (Message.pending_question). Returns
    (tool_result_text, new_message_payload):
    - tool_result_text is sent back to the LLM so its current turn wraps up
      gracefully instead of treating this as a normal completed result.
    - new_message_payload describes the newly-created Message (None on the
      backoff path below) so the tools-node dispatch site can thread it
      through AgentState -- otherwise the pending-question card would never
      reach the frontend: it's a message created out-of-band mid-turn, not
      part of the current turn's own token stream.

    Called from make_tools_node's dispatch branch, not from
    make_workflow_tool's own _run closure -- that closure has no
    conversation_id in scope (it's built once per workflow, not per
    invocation); AgentState.conversation_id is only available here, at the
    tools-node call site.
    """
    from app.core.tenant_context import get_current_tenant
    from app.db.session import tenant_scoped_session
    from app.models import AgentWorkflow, Message, WorkflowPausedRun

    from sqlalchemy import select

    conversation_uuid = uuid.UUID(conversation_id)
    tenant_id = get_current_tenant()

    async with tenant_scoped_session() as session:
        existing = await session.scalar(
            select(WorkflowPausedRun).where(WorkflowPausedRun.conversation_id == conversation_uuid)
        )
        if existing is not None:
            return "A question is already pending for this conversation -- waiting for the user's answer before continuing.", None

        workflow = await session.scalar(
            select(AgentWorkflow).where(
                AgentWorkflow.tenant_id == tenant_id,
                AgentWorkflow.slug == agent_workflow_slug,
            )
        )
        pending_question = {
            "node_id": artifact["paused_at_node_id"],
            "question": artifact["pending_question"]["question"],
            "answer_type": artifact["pending_question"]["answer_type"],
            "options": artifact["pending_question"]["options"],
            "answer": None,
            "answered_at": None,
        }
        message = Message(
            conversation_id=conversation_uuid,
            role="assistant",
            agent_id=agent_slug,
            content=artifact["pending_question"]["question"],
            pending_question=pending_question,
        )
        session.add(message)
        await session.flush()

        session.add(WorkflowPausedRun(
            conversation_id=conversation_uuid,
            agent_workflow_id=workflow.id,
            workflow_version_id=workflow.published_version_id,
            message_id=message.id,
            paused_at_node_id=artifact["paused_at_node_id"],
            variables=artifact["variables"],
            skipped_node_ids=artifact["skipped_node_ids"],
        ))
        await session.commit()
        message_id = str(message.id)
        created_at = message.created_at.isoformat()

    new_message_payload = {
        "message_id": message_id,
        "created_at": created_at,
        "agent_id": agent_slug,
        "pending_question": pending_question,
    }
    return "I've asked a follow-up question -- let me know once you've answered.", new_message_payload
async def _persist_workflow_run_result(agent_slug: str, workflow_slug: str, skipped_steps: list[dict]) -> None:
    """Record the outcome of a workflow run for the "last run" admin panel.

    Fire-and-forget (see spawn_background) -- never raises, never blocks
    the chat response. workflow_slug alone (+ tenant) already identifies a
    single row, since slugs are tenant-unique; agent_slug is only used for
    the debug log below.
    """
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.core.tenant_context import get_current_tenant
    from app.db.session import tenant_scoped_session
    from app.models import AgentWorkflow

    tenant_id = get_current_tenant()
    if tenant_id is None:
        return

    try:
        async with tenant_scoped_session() as session:
            row = await session.scalar(
                select(AgentWorkflow).where(
                    AgentWorkflow.tenant_id == tenant_id,
                    AgentWorkflow.slug == workflow_slug,
                )
            )
            if row is None:
                return
            row.last_run_at = datetime.now(UTC)
            row.last_run_skipped_steps = skipped_steps
            await session.commit()
    except Exception:
        logger.debug("Failed to persist workflow run result for agent=%s", agent_slug, exc_info=True)
