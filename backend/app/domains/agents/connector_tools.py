"""Connector-bound catalog tool construction, shared by the workflow
executor (workflows.py) and the chat tools node (graph.py).

A ToolDefinition with a connector_slug pins its execution to one
tenant-scoped connector resolved server-side, so the caller can never pick a
transport at run time. Handlers that require a connector (snowflake_query,
the s3_* family) raise when the definition lacks one; handlers where the
connector is optional (send_email, which falls back to the platform mailer)
return None so the caller can fall back to TOOL_REGISTRY.
"""

from typing import Any

from langchain_core.tools import StructuredTool

from app.domains.agents.tools_snowflake import make_snowflake_definition_tools


def _s3_factory(tool_slug: str, connector_slug: str, definition: dict) -> list[StructuredTool]:
    from app.domains.agents.tools_s3 import make_s3_tool

    return [make_s3_tool(
        tool_slug,
        connector_slug,
        definition.get("description") or "",
        definition.get("handler_key") or "",
        definition.get("resource_scope"),
    )]


def _email_factory(tool_slug: str, connector_slug: str, definition: dict) -> list[StructuredTool]:
    from app.domains.agents.tools_email import make_email_connector_tool

    return [make_email_connector_tool(
        tool_slug,
        connector_slug,
        definition.get("description") or "Send an email.",
    )]


def _snowflake_factory(tool_slug: str, connector_slug: str, definition: dict) -> list[StructuredTool]:
    return make_snowflake_definition_tools(
        tool_slug,
        connector_slug,
        definition.get("description") or "Query approved Snowflake data.",
        definition.get("resource_scope"),
    )


def _mcp_factory(tool_slug: str, connector_slug: str, definition: dict) -> list[StructuredTool]:
    from app.domains.agents.tools_mcp import make_mcp_tool

    return [make_mcp_tool(tool_slug, connector_slug, definition)]


# handler_key -> (factory, connector_is_required)
CONNECTOR_TOOL_FACTORIES: dict[str, tuple[Any, bool]] = {
    "snowflake_query": (_snowflake_factory, True),
    "send_email": (_email_factory, False),
    "s3_list_objects": (_s3_factory, True),
    "s3_get_object": (_s3_factory, True),
    "s3_put_object": (_s3_factory, True),
    # MCP tools are always bound to their connector: no registry fallback.
    "mcp_tool": (_mcp_factory, True),
}


def build_connector_bound_tools(tool_slug: str, definition: dict) -> list[StructuredTool] | None:
    """Build the connector-bound tools for one catalog definition.

    Returns None when the handler has no connector factory, or when the
    connector is optional for the handler and the definition does not bind
    one (registry fallback). Raises ValueError when the handler requires a
    connector the definition does not name.
    """
    handler_key = definition.get("handler_key") or tool_slug
    entry = CONNECTOR_TOOL_FACTORIES.get(handler_key)
    if entry is None:
        return None
    factory, connector_required = entry
    connector_slug = definition.get("connector_slug")
    if not connector_slug:
        if connector_required:
            raise ValueError(f"Tool '{tool_slug}' has no connector configured")
        return None
    return factory(tool_slug, connector_slug, definition)
