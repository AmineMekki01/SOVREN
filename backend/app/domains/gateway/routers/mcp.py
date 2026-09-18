"""MCP (Model Context Protocol) server endpoint.

Exposes a platform agent as an MCP tool so external LLM clients (Claude
Desktop, Cursor, Windsurf) can invoke it via the Streamable HTTP transport.

The protocol is JSON-RPC 2.0 over HTTP. We implement the four methods an
MCP tool client needs: initialize, ping, tools/list, tools/call.
"""
import logging
import uuid

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.api.deps import DbSession
from app.core.errors import ErrorCode, classify_exception, public_error
from app.domains.agents.api_keys import hash_api_key, is_api_key
from app.domains.agents.runtime import AgentRuntime, get_runtime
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
    db: DbSession,
):
    """Handle MCP JSON-RPC requests. Auth is via the Authorization header
    (Bearer sovren_sk_...) or the URL path key."""
    api_key = await _resolve_api_key(request)
    if api_key is None:
        return _error_response(
            None, -32001, ErrorCode.AUTHENTICATION_REQUIRED,
            detail="Invalid or missing API key",
        )

    body = await request.json()
    method = body.get("method")
    req_id = body.get("id")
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
        agent = await _get_agent(api_key.agent_slug)
        if agent is None:
            return _result(req_id, {"tools": []})
        return _result(req_id, {"tools": [_agent_as_tool(agent)]})

    if method == "tools/call":
        try:
            return await _handle_tool_call(api_key, params, db, request)
        except Exception as exc:
            logger.exception("MCP tool call failed for agent=%s", api_key.agent_slug)
            error = classify_exception(exc)
            return _error_response(
                req_id,
                -32000,
                error.code,
                detail=error.detail,
                retryable=error.retryable,
            )

    return _error_response(
        req_id, -32601, ErrorCode.INVALID_REQUEST, detail=f"Method not found: {method}"
    )


async def _handle_tool_call(api_key: AgentApiKey, params: dict, db: DbSession, request: Request):
    """Execute a tools/call request: invoke the agent and return its
    response as MCP text content."""
    tool_name = params.get("name")
    if tool_name != api_key.agent_slug:
        return _error_response(
            params.get("_id"),
            -32602,
            ErrorCode.PERMISSION_DENIED,
            detail=f"This key is scoped to agent '{api_key.agent_slug}', not '{tool_name}'",
        )

    args = params.get("arguments", {})
    message = args.get("message", "")
    if not message:
        return _error_response(
            None, -32602, ErrorCode.INVALID_REQUEST, detail="Missing 'message' argument"
        )

    if api_key.created_by is None:
        return _error_response(
            None,
            -32602,
            ErrorCode.PERMISSION_DENIED,
            detail="API key has no associated user",
        )

    conversation = await _ensure_conversation(None, api_key, db)
    await _persist_user_message(conversation.id, message, db)

    runtime: AgentRuntime = await get_runtime(request)
    agent_registry, tenant_graph = await runtime.for_tenant()
    if api_key.agent_slug not in agent_registry:
        return _error_response(None, -32000, ErrorCode.AGENT_UNAVAILABLE)

    content, sources = await _run_agent_collect(
        graph=tenant_graph,
        conversation_id=conversation.id,
        agent_slug=api_key.agent_slug,
        message=message,
        user_id=api_key.created_by,
    )
    response_content = content
    if sources:
        response_content = _strip_trailing_sources_block(content, True)
        response_content += _render_sources_markdown(sources, base_url=str(request.base_url))

    message_id = uuid.uuid4()
    await _persist_assistant_message(conversation.id, message_id, api_key.agent_slug, content, db, citations=sources)

    return _result(None, {
        "content": [{"type": "text", "text": response_content}],
        "isError": False,
    })


async def _resolve_api_key(request: Request) -> AgentApiKey | None:
    """Get the API key from the middleware's scope state (Authorization
    header) or from the URL query param `key` (for MCP clients that can't
    set custom headers)."""
    key = request.scope.get("state", {}).get("api_key")
    if key is not None:
        return key

    raw = request.query_params.get("key")
    if raw and is_api_key(raw):
        from sqlalchemy import select as sa_select
        from app.db.session import async_session_factory
        key_hash = hash_api_key(raw)
        async with async_session_factory() as session:
            row = await session.scalar(
                sa_select(AgentApiKey).where(
                    AgentApiKey.key_hash == key_hash,
                    AgentApiKey.revoked_at.is_(None),
                )
            )
            return row
    return None


async def _get_agent(slug: str) -> AgentSettings | None:
    from sqlalchemy import select as sa_select
    from app.db.session import async_session_factory
    async with async_session_factory() as session:
        return await session.scalar(
            sa_select(AgentSettings).where(AgentSettings.slug == slug)
        )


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
