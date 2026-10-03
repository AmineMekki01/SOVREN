"""Connector-bound MCP tool factory.

An imported MCP tool becomes a StructuredTool whose argument schema is the
imported remote input schema. The connector, remote tool name, and schema
snapshot come from the tenant's ToolDefinition row, resolved fresh on every
invocation, so disabling or deleting the definition, connector, or secret
prevents new calls (an already-running remote call is not recalled).

The coroutine never performs remote discovery at graph build time and never
lets the model choose the endpoint, token, or remote name.
"""

import asyncio
import json
import logging
import time
from typing import Any

from langchain_core.tools import StructuredTool
from sqlalchemy import select

from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.domains.connectors.services import mcp as mcp_service
from app.models import Connector, ToolDefinition

logger = logging.getLogger(__name__)

MCP_TOOL_HANDLER = "mcp_tool"


def coerce_mcp_workflow_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """JSON-decode string arguments whose declared property type is non-string.

    Only workflow tool nodes call this: workflow literal values may arrive as
    JSON text, while chat arguments are always validated strictly. Coercion
    applies only where the imported schema declares a
    number/integer/boolean/object/array property.
    """
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return arguments
    coerced = dict(arguments)
    for key, value in arguments.items():
        if not isinstance(value, str):
            continue
        spec = properties.get(key)
        if not isinstance(spec, dict) or spec.get("type") not in (
            "number", "integer", "boolean", "object", "array",
        ):
            continue
        try:
            coerced[key] = json.loads(value)
        except ValueError:
            pass
    return coerced


async def _call_bound_tool(
    tool_slug: str,
    connector_slug: str,
    captured_scope: dict[str, Any],
    captured_schema: dict[str, Any],
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Resolve the live binding and invoke the remote tool."""
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise mcp_service.McpCallError("unavailable", "No tenant context is active.")

    remote_name = captured_scope.get("tool_name")
    schema_hash = captured_scope.get("schema_hash")
    if not isinstance(remote_name, str) or not remote_name or not isinstance(schema_hash, str):
        raise mcp_service.McpCallError("tool_definition_changed", "The tool binding is incomplete.")

    async with tenant_scoped_session() as db:
        definition = await db.scalar(
            select(ToolDefinition).where(
                ToolDefinition.slug == tool_slug,
                ToolDefinition.tenant_id == tenant_id,
                ToolDefinition.handler_key == MCP_TOOL_HANDLER,
                ToolDefinition.connector_slug == connector_slug,
            )
        )
        if definition is None or not definition.is_enabled:
            raise mcp_service.McpCallError("disabled", "The tool is disabled or no longer exists.")
        live_scope = definition.resource_scope if isinstance(definition.resource_scope, dict) else {}
        live_schema = (definition.input_schema or {}).get("json_schema")
        if (
            live_scope.get("tool_name") != remote_name
            or live_scope.get("schema_hash") != schema_hash
            or live_schema != captured_schema
        ):
            raise mcp_service.McpCallError(
                "tool_definition_changed",
                "The tool definition changed; contact an administrator.",
            )
        connector = await db.scalar(
            select(Connector).where(
                Connector.slug == connector_slug,
                Connector.tenant_id == tenant_id,
                Connector.connector_type == "mcp",
            )
        )
        if connector is None:
            raise mcp_service.McpCallError("unavailable", "The MCP connector is not available.")
        credentials = mcp_service.mcp_connector_credentials(connector)

    arg_error = mcp_service.validate_tool_arguments(captured_schema, arguments)
    if arg_error:
        raise mcp_service.McpCallError("invalid_arguments", "The arguments do not match the tool schema.")

    return await mcp_service.call_remote_tool(
        connector,
        credentials,
        remote_name=remote_name,
        expected_schema_hash=schema_hash,
        arguments=arguments,
    )


def make_mcp_tool(tool_slug: str, connector_slug: str, definition: dict) -> StructuredTool:
    """Build a StructuredTool that invokes a bound remote MCP tool.

    ``definition`` is the tenant's catalog entry at graph build time; its
    scope and schema are captured and re-verified against the live row on
    every call. No remote access happens here.
    """
    input_schema = definition.get("input_schema") if isinstance(definition.get("input_schema"), dict) else {}
    captured_schema = input_schema.get("json_schema")
    if not isinstance(captured_schema, dict):
        captured_schema = {"type": "object", "properties": {}}
    captured_scope = definition.get("resource_scope") if isinstance(definition.get("resource_scope"), dict) else {}
    description = definition.get("description") or "Remote MCP tool."

    async def _invoke(**kwargs: Any) -> str:
        started = time.monotonic()
        status = "ok"
        try:
            envelope = await _call_bound_tool(tool_slug, connector_slug, captured_scope, captured_schema, kwargs)
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Exception as exc:
            if any(
                isinstance(leaf, asyncio.CancelledError)
                for leaf in mcp_service._leaf_exceptions(exc)
            ):
                status = "cancelled"
                raise
            status = "error"
            envelope = mcp_service.mcp_error_envelope(exc)
        if not envelope.get("ok"):
            status = envelope.get("error", "error")
        logger.info(
            "mcp_tool tool=%s connector=%s tenant=%s status=%s duration_ms=%d",
            tool_slug,
            connector_slug,
            str(get_current_tenant() or ""),
            status,
            int((time.monotonic() - started) * 1000),
        )
        return json.dumps(envelope)

    return StructuredTool.from_function(
        coroutine=_invoke,
        name=tool_slug.replace("-", "_"),
        description=description,
        args_schema=captured_schema,
        infer_schema=False,
    )
