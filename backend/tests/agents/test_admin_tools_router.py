"""Tests for the reusable admin Tool Catalog API."""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.main import app as fastapi_app
from app.models import Connector, ToolDefinition

pytestmark = pytest.mark.asyncio


@pytest.fixture
def mock_runtime():
    runtime = AsyncMock()
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def _seed_snowflake_connector(session_factory):
    async with session_factory() as session:
        connector = Connector(
            slug="snowflake-prod",
            name="Snowflake Production",
            connector_type="snowflake",
            config={"database": "ANALYTICS", "allowed_schemas": ["PUBLIC"]},
        )
        session.add(connector)
        await session.commit()
        return connector


async def test_tool_catalog_requires_admin(client, auth_headers):
    response = await client.get("/api/admin/tool-definitions", headers=auth_headers)

    assert response.status_code == 403


async def test_list_tool_definitions_seeds_registered_handlers(client, admin_headers):
    response = await client.get("/api/admin/tool-definitions", headers=admin_headers)

    assert response.status_code == 200
    assert {tool["slug"] for tool in response.json()} >= {
        "web_search",
        "create_jira_ticket",
        "get_my_jira_tickets",
        "get_jira_ticket",
        "execute_code",
    }


async def test_list_tool_definitions_excludes_connectorless_snowflake_handler(client, admin_headers):
    response = await client.get("/api/admin/tool-definitions", headers=admin_headers)

    assert response.status_code == 200
    assert "snowflake_query" not in {tool["slug"] for tool in response.json()}


async def test_list_registered_handlers_includes_snowflake(client, admin_headers):
    response = await client.get("/api/admin/tool-definitions/handlers", headers=admin_headers)

    assert response.status_code == 200
    assert "snowflake_query" in {handler["handler_key"] for handler in response.json()}


async def test_create_tool_definition_requires_registered_handler(client, admin_headers):
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "unknown-tool",
            "name": "Unknown",
            "description": "Should not execute.",
            "handler_key": "arbitrary_code",
        },
    )

    assert response.status_code == 422


async def test_create_snowflake_tool_requires_connector(client, admin_headers):
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "query-revenue",
            "name": "Query Revenue",
            "description": "Use for current revenue questions.",
            "handler_key": "snowflake_query",
        },
    )

    assert response.status_code == 422
    assert "connector" in response.json()["detail"]


async def test_create_update_and_delete_tool_definition(
    client, admin_headers, session_factory, mock_runtime
):
    await _seed_snowflake_connector(session_factory)
    create_response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "query-revenue",
            "name": "Query Revenue",
            "description": "Use for current revenue questions.",
            "handler_key": "snowflake_query",
            "connector_slug": "snowflake-prod",
            "resource_scope": {"allowed_tables": ["REVENUE"]},
        },
    )

    assert create_response.status_code == 201
    assert create_response.json()["connector_slug"] == "snowflake-prod"
    assert create_response.json()["resource_scope"] == {"allowed_tables": ["REVENUE"]}

    update_response = await client.put(
        "/api/admin/tool-definitions/query-revenue",
        headers=admin_headers,
        json={"description": "Use for current regional revenue questions."},
    )

    assert update_response.status_code == 200
    assert update_response.json()["description"] == "Use for current regional revenue questions."
    assert mock_runtime.refresh_graph.await_count == 2

    delete_response = await client.delete(
        "/api/admin/tool-definitions/query-revenue",
        headers=admin_headers,
    )

    assert delete_response.status_code == 204
    async with session_factory() as session:
        assert await session.scalar(
            select(ToolDefinition).where(ToolDefinition.slug == "query-revenue")
        ) is None


async def _seed_smtp_connector(session_factory, slug="acme-smtp"):
    async with session_factory() as session:
        connector = Connector(
            slug=slug,
            name="Acme SMTP",
            connector_type="smtp",
            config=None,
        )
        session.add(connector)
        await session.commit()
        return connector


async def test_create_send_email_tool_with_smtp_connector(client, admin_headers, session_factory, mock_runtime):
    await _seed_smtp_connector(session_factory)
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "send-email-acme",
            "name": "Send email via Acme",
            "description": "Send an email through Acme's own SMTP account.",
            "handler_key": "send_email",
            "connector_slug": "acme-smtp",
        },
    )

    assert response.status_code == 201
    assert response.json()["connector_slug"] == "acme-smtp"


async def test_create_send_email_tool_rejects_non_smtp_connector(client, admin_headers, session_factory, mock_runtime):
    await _seed_snowflake_connector(session_factory)
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "send-email-wrong",
            "name": "Send email wrong",
            "description": "Send an email through the wrong connector type.",
            "handler_key": "send_email",
            "connector_slug": "snowflake-prod",
        },
    )

    assert response.status_code == 422
    assert "smtp" in response.json()["detail"]


async def _seed_s3_connector(session_factory, slug="acme-s3"):
    async with session_factory() as session:
        connector = Connector(
            slug=slug,
            name="Acme S3",
            connector_type="s3",
            config={"bucket": "acme-reports", "allowed_prefixes": ["exports/"]},
        )
        session.add(connector)
        await session.commit()
        return connector


async def test_create_s3_tool_requires_s3_connector(client, admin_headers, session_factory, mock_runtime):
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "list-reports",
            "name": "List reports",
            "description": "List report objects.",
            "handler_key": "s3_list_objects",
        },
    )
    assert response.status_code == 422
    assert "connector" in response.json()["detail"]

    await _seed_smtp_connector(session_factory)
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "list-reports",
            "name": "List reports",
            "description": "List report objects.",
            "handler_key": "s3_list_objects",
            "connector_slug": "acme-smtp",
        },
    )
    assert response.status_code == 422


async def test_create_s3_tool_with_connector_seeds_input_schema(client, admin_headers, session_factory, mock_runtime):
    await _seed_s3_connector(session_factory)
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "put-report",
            "name": "Put report",
            "description": "Write a report object.",
            "handler_key": "s3_put_object",
            "connector_slug": "acme-s3",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["connector_slug"] == "acme-s3"
    assert {f["name"] for f in body["input_schema"]["fields"]} == {"key", "content", "content_type"}


async def test_list_tool_definitions_backfills_missing_builtin_input_schema(client, admin_headers, session_factory, mock_runtime):
    """A builtin row seeded before input_schema existed (NULL) must gain the
    declared schema on the next list call, or the workflow editor cannot
    render per-argument inputs for it."""
    async with session_factory() as session:
        session.add(ToolDefinition(
            slug="send_email",
            name="Send email",
            description="Send one email.",
            handler_key="send_email",
            category="Communication",
            read_only=False,
            is_enabled=True,
        ))
        await session.commit()

    response = await client.get("/api/admin/tool-definitions", headers=admin_headers)

    assert response.status_code == 200
    tool = next(t for t in response.json() if t["slug"] == "send_email")
    field_names = {f["name"] for f in tool["input_schema"]["fields"]}
    assert field_names == {"to", "subject", "body", "to_name"}


async def _seed_mcp_connector(session_factory, slug="acme-mcp"):
    async with session_factory() as session:
        connector = Connector(
            slug=slug,
            name="Acme MCP",
            connector_type="mcp",
            config={"url": "https://mcp.example.com/mcp", "enabled": True},
        )
        session.add(connector)
        await session.commit()
        return connector


async def _seed_mcp_tool(session_factory, slug="mcp-acme-mcp-get-user-deadbeef", connector_slug="acme-mcp"):
    async with session_factory() as session:
        tool = ToolDefinition(
            slug=slug,
            name="Get user",
            description="Remote get_user.",
            handler_key="mcp_tool",
            connector_slug=connector_slug,
            resource_scope={"tool_name": "get_user", "schema_hash": "abc123"},
            input_schema={"json_schema": {"type": "object", "properties": {"q": {"type": "string"}}}, "fields": [{"name": "q", "description": ""}]},
            category="MCP",
            read_only=False,
            is_enabled=True,
        )
        session.add(tool)
        await session.commit()
        return tool


async def test_mcp_tool_cannot_be_created_via_generic_endpoint(client, admin_headers, session_factory, mock_runtime):
    await _seed_mcp_connector(session_factory)
    response = await client.post(
        "/api/admin/tool-definitions",
        headers=admin_headers,
        json={
            "slug": "sneaky-mcp",
            "name": "Sneaky MCP",
            "description": "Should not be creatable directly.",
            "handler_key": "mcp_tool",
            "connector_slug": "acme-mcp",
            "resource_scope": {"tool_name": "x", "schema_hash": "0" * 64},
        },
    )

    assert response.status_code == 422
    assert "discovery" in response.json()["detail"]


async def test_connectorless_mcp_tool_is_never_seeded(client, admin_headers):
    response = await client.get("/api/admin/tool-definitions", headers=admin_headers)

    assert response.status_code == 200
    assert "mcp_tool" not in {tool["handler_key"] for tool in response.json() if not tool["connector_slug"]}


async def test_mcp_handler_is_listed_for_editing(client, admin_headers):
    response = await client.get("/api/admin/tool-definitions/handlers", headers=admin_headers)

    assert "mcp_tool" in {handler["handler_key"] for handler in response.json()}


async def test_mcp_tool_update_keeps_remote_binding_immutable(client, admin_headers, session_factory, mock_runtime):
    await _seed_mcp_connector(session_factory)
    await _seed_mcp_tool(session_factory)
    slug = "mcp-acme-mcp-get-user-deadbeef"

    for payload in (
        {"resource_scope": {"tool_name": "other", "schema_hash": "abc123"}},
        {"connector_slug": "other-connector"},
        {"connector_slug": None},
        {"input_schema": {"json_schema": {"type": "object"}}},
    ):
        response = await client.put(
            f"/api/admin/tool-definitions/{slug}",
            headers=admin_headers,
            json=payload,
        )
        assert response.status_code == 422, payload

    # Equal values are accepted as a no-op, and metadata stays editable.
    response = await client.put(
        f"/api/admin/tool-definitions/{slug}",
        headers=admin_headers,
        json={
            "resource_scope": {"tool_name": "get_user", "schema_hash": "abc123"},
            "name": "Renamed MCP tool",
            "is_enabled": False,
        },
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed MCP tool"
    assert response.json()["is_enabled"] is False
    assert response.json()["resource_scope"]["tool_name"] == "get_user"
