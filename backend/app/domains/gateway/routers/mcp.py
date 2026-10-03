"""MCP (Model Context Protocol) server endpoint.

Exposes a platform agent as an MCP tool so external LLM clients (Claude
Desktop, Cursor, Windsurf) can invoke it via the Streamable HTTP transport.

The protocol is JSON-RPC 2.0 over HTTP. We implement the four methods an
MCP tool client needs: initialize, ping, tools/list, tools/call.
"""
import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.deps import ApiKeyDep, DbSession
from app.core.errors import ErrorCode, classify_exception, public_error
from app.core.execution_context import activate, flush_usage, new_turn_context
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)
from app.domains.agents.runtime.loader import AgentRuntime, get_runtime
from app.domains.gateway.routers.gateway import (
    _ensure_conversation,
    _persist_assistant_message,
    _persist_user_message,
    _render_sources_markdown,
    _run_agent_collect,
    _strip_trailing_sources_block,
)
from app.models import AgentSettings, AgentApiKey

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/gateway/mcp", tags=["mcp"])

_PROTOCOL_VERSION = "2025-06-18"
_SERVER_NAME = "sovren-agent"
_SERVER_VERSION = "1.0.0"


@router.post("")
async def mcp_endpoint(
    request: Request,
    api_key: ApiKeyDep,
    db: DbSession,
):
    """Handle an authenticated MCP JSON-RPC request.

    ``ApiKeyDep`` deliberately relies on ``TenantMiddleware`` rather than
    resolving a raw key here: the tenant context must be established before
    ``DbSession`` is created.
    """
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return _error_response(
            None, -32700, ErrorCode.INVALID_REQUEST, detail="Parse error"
        )

    validation_error = _validate_request(body)
    if validation_error is not None:
        return validation_error

    # _validate_request establishes these types for the remainder of the
    # handler. Keeping the original value preserves JSON-RPC request IDs.
    req_id = body.get("id")
    method = body["method"]
    params = body.get("params", {})

    if method == "initialize":
        return _result(req_id, {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": _SERVER_NAME, "version": _SERVER_VERSION},
        })

    if method == "ping":
        return _result(req_id, {})

    if method == "tools/list":
        agent = await _get_agent(api_key, db)
        if agent is None:
            return _result(req_id, {"tools": []})
        return _result(req_id, {"tools": [_agent_as_tool(agent)]})

    if method == "tools/call":
        try:
            return await _handle_tool_call(api_key, params, req_id, db, request)
        except Exception as exc:
            logger.exception("MCP tool call failed for agent=%s", api_key.agent_slug)
            error = classify_exception(exc)
            return _error_response(
                req_id,
                -32603,
                error.code,
                detail=error.detail,
                retryable=error.retryable,
            )

    return _error_response(
        req_id, -32601, ErrorCode.INVALID_REQUEST, detail="Method not found"
    )


async def _handle_tool_call(
    api_key: AgentApiKey,
    params: dict[str, Any],
    req_id: str | int | None,
    db: DbSession,
    request: Request,
) -> JSONResponse:
    """Execute a tools/call request: invoke the agent and return its
    response as MCP text content."""
    tool_name = params.get("name")
    if not isinstance(tool_name, str) or tool_name != api_key.agent_slug:
        return _error_response(
            req_id,
            -32602,
            ErrorCode.INVALID_REQUEST,
            detail="Invalid tool name",
        )

    args = params.get("arguments", {})
    if not isinstance(args, dict):
        return _error_response(
            req_id, -32602, ErrorCode.INVALID_REQUEST, detail="Invalid tool arguments"
        )
    message = args.get("message", "")
    if not isinstance(message, str) or not message.strip():
        return _error_response(
            req_id, -32602, ErrorCode.INVALID_REQUEST, detail="Missing or invalid 'message' argument"
        )

    if api_key.created_by is None:
        return _error_response(
            req_id,
            -32602,
            ErrorCode.PERMISSION_DENIED,
            detail="API key has no associated user",
        )

    if await _get_agent(api_key, db) is None:
        return _error_response(
            req_id, -32001, ErrorCode.AGENT_UNAVAILABLE, detail="Agent is unavailable"
        )

    conversation = await _ensure_conversation(None, api_key, db)
    await _persist_user_message(conversation.id, message, db)
    message_id = uuid.uuid4()

    runtime: AgentRuntime = await get_runtime(request)
    agent_registry, tenant_graph = await runtime.for_tenant()
    if api_key.agent_slug not in agent_registry:
        return _error_response(req_id, -32001, ErrorCode.AGENT_UNAVAILABLE)

    turn_ctx = await new_turn_context(
        db=db,
        tenant_id=api_key.tenant_id,
        channel="api",
        actor_type="api_key",
        actor_id=api_key.id,
        user_id=api_key.created_by,
        conversation_id=conversation.id,
        message_id=message_id,
        agent_slug=api_key.agent_slug,
    )
    spec = agent_registry[api_key.agent_slug]
    credit_check = await check_and_reserve_credit(
        api_key.tenant_id,
        estimate_reservation_eur(
            spec.default_model,
            web_search_calls=int("web_search" in (spec.tools or [])),
        ),
    )
    if credit_check.hard_blocked:
        return _error_response(
            req_id, -32003, ErrorCode.CREDIT_EXHAUSTED, detail=CREDIT_BLOCKED_MESSAGE
        )

    try:
        with activate(turn_ctx):
            try:
                content, sources = await _run_agent_collect(
                    graph=tenant_graph,
                    conversation_id=conversation.id,
                    agent_slug=api_key.agent_slug,
                    message=message,
                    user_id=api_key.created_by,
                    message_id=message_id,
                )
            finally:
                await flush_usage()
    finally:
        if credit_check.reserved_eur is not None:
            await release_tenant_credit_reservation(api_key.tenant_id, credit_check.reserved_eur)
    response_content = content
    if sources:
        response_content = _strip_trailing_sources_block(content, True)
        response_content += _render_sources_markdown(sources, base_url=str(request.base_url))

    await _persist_assistant_message(conversation.id, message_id, api_key.agent_slug, content, db, citations=sources)

    return _result(req_id, {
        "content": [{"type": "text", "text": response_content}],
        "isError": False,
    })


async def _get_agent(api_key: AgentApiKey, db: DbSession) -> AgentSettings | None:
    """Return this key's published agent through the request-scoped session."""
    return await db.scalar(
        select(AgentSettings).where(
            AgentSettings.slug == api_key.agent_slug,
            AgentSettings.is_published.is_(True),
        )
    )


def _validate_request(body: Any) -> JSONResponse | None:
    """Validate the JSON-RPC envelope before method dispatch.

    JSON-RPC permits string, number, or null request IDs. Bool is excluded
    even though Python treats it as an int, because it is not a JSON-RPC
    Number identifier.
    """
    if not isinstance(body, dict):
        return _error_response(None, -32600, ErrorCode.INVALID_REQUEST, detail="Invalid Request")

    req_id = body.get("id")
    if "id" in body and (isinstance(req_id, bool) or not isinstance(req_id, str | int | float | type(None))):
        return _error_response(None, -32600, ErrorCode.INVALID_REQUEST, detail="Invalid Request")
    if body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str) or not body["method"]:
        return _error_response(req_id, -32600, ErrorCode.INVALID_REQUEST, detail="Invalid Request")
    if "params" in body and not isinstance(body["params"], dict):
        return _error_response(req_id, -32602, ErrorCode.INVALID_REQUEST, detail="Invalid params")
    return None


def _agent_as_tool(agent: AgentSettings) -> dict:
    return {
        "name": agent.slug,
        "description": agent.description or agent.name,
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": f"The message to send to {agent.name}",
                },
            },
            "required": ["message"],
        },
    }


def _result(req_id, result) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


def _error_response(
    req_id,
    rpc_code: int,
    error_code: ErrorCode,
    *,
    detail: str | None = None,
    retryable: bool | None = None,
) -> JSONResponse:
    error = public_error(error_code, detail=detail, retryable=retryable)
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": rpc_code,
                "message": error.detail,
                "data": {"code": error.code.value, "retryable": error.retryable},
            },
        },
        status_code=status.HTTP_400_BAD_REQUEST,
    )
