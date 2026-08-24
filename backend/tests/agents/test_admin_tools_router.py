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
