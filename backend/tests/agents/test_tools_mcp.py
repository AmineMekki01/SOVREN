"""Runtime tests for connector-bound MCP tools (agents/tools_mcp.py).

The remote call itself is patched at the service boundary; these tests cover
what tools_mcp owns: tenant-scoped live resolution of the definition and
connector, schema/scope drift refusal, local argument validation, and the
stable JSON envelope.
"""

import asyncio
import json
import uuid
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from app.core.config import settings
from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.domains.connectors.services import mcp as mcp_service
from app.domains.connectors.services.credentials import encrypt_credentials
from app.domains.agents.tools.mcp import make_mcp_tool
from app.models import Connector, Secret, ToolDefinition
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio

ENDPOINT = "https://mcp.example.com/mcp"
TOOL_SLUG = "mcp-acme-mcp-get-user-deadbeef"
SCHEMA = {"type": "object", "properties": {"q": {"type": "string"}, "n": {"type": "integer"}}}
HASH = mcp_service.tool_schema_hash(SCHEMA, None)
OTHER_TENANT = uuid.UUID("00000000-0000-0000-0000-000000000099")


def _definition(**overrides):
    definition = {
        "resource_scope": {"tool_name": "get_user", "schema_hash": HASH},
        "input_schema": {"json_schema": SCHEMA, "fields": [{"name": "q", "description": ""}]},
        "description": "Get a user.",
    }
    definition.update(overrides)
    return definition


async def _seed(session_factory, *, tool_enabled=True, connector_enabled=True, tenant=DEFAULT_TEST_TENANT, token="tok-live"):
    async with session_factory() as session:
        secret = Secret(
            slug=f"mcp-secret-{tenant}",
            name="MCP",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": token}),
            tenant_id=tenant,
        )
        connector = Connector(
            slug="acme-mcp",
            name="Acme MCP",
            connector_type="mcp",
            secret=secret,
            config={"url": ENDPOINT, "enabled": connector_enabled},
            tenant_id=tenant,
        )
        tool = ToolDefinition(
            slug=TOOL_SLUG,
            name="Get user",
            description="Get a user.",
            handler_key="mcp_tool",
            connector_slug="acme-mcp",
            resource_scope={"tool_name": "get_user", "schema_hash": HASH},
            input_schema={"json_schema": SCHEMA, "fields": [{"name": "q", "description": ""}]},
            category="MCP",
            read_only=False,
            is_enabled=tool_enabled,
            tenant_id=tenant,
        )
        session.add_all([secret, connector, tool])
        await session.commit()


def _tool(definition=None):
    return make_mcp_tool(TOOL_SLUG, "acme-mcp", definition or _definition())


async def test_tool_exposes_only_the_remote_schema_properties(monkeypatch):
    tool = _tool()
    assert set(tool.args_schema["properties"]) == {"q", "n"}
    assert tool.name == TOOL_SLUG.replace("-", "_")
    assert len(tool.name) <= 64


async def test_successful_call_returns_envelope(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    seen = {}

    async def fake_call(connector, credentials, **kwargs):
        seen["credentials"] = credentials
        seen["kwargs"] = kwargs
        return {"ok": True, "content": [{"type": "text", "text": "hi"}]}

    monkeypatch.setattr(mcp_service, "call_remote_tool", fake_call)
    out = json.loads(await _tool().ainvoke({"q": "ada"}))

    assert out == {"ok": True, "content": [{"type": "text", "text": "hi"}]}
    assert seen["credentials"] == {"bearer_token": "tok-live"}
    assert seen["kwargs"]["remote_name"] == "get_user"
    assert seen["kwargs"]["arguments"] == {"q": "ada"}
    assert seen["kwargs"]["expected_schema_hash"] == HASH


async def test_unknown_arguments_never_reach_the_remote(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x", "smuggle": "yes"}))
    assert out["ok"] is False
    assert out["error"] == "invalid_arguments"
    spy.assert_not_awaited()


async def test_wrong_argument_type_never_reaches_the_remote(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": 42}))
    assert out["ok"] is False and out["error"] == "invalid_arguments"
    spy.assert_not_awaited()


async def test_chat_string_arguments_are_not_coerced(session_factory, monkeypatch):
    """Chat arguments are strict JSON-typed: a string "42" must fail an
    integer property. JSON coercion only exists on the workflow path."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x", "n": "42"}))
    assert out["ok"] is False and out["error"] == "invalid_arguments"
    spy.assert_not_awaited()


async def test_missing_tenant_refuses_call(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    token = set_current_tenant(None)
    try:
        out = json.loads(await _tool().ainvoke({"q": "x"}))
    finally:
        reset_current_tenant(token)
    assert out["ok"] is False


async def test_wrong_tenant_definition_is_disabled(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory, tenant=OTHER_TENANT)
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "disabled"
    spy.assert_not_awaited()


async def test_disabled_tool_is_refused(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory, tool_enabled=False)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "disabled"


async def test_disabled_connector_is_refused_without_patching(session_factory, monkeypatch):
    """The connector's own enabled flag is checked inside the service, so this
    exercises the real call path up to the disabled check (no network)."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory, connector_enabled=False)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "disabled"


async def test_schema_drift_in_live_definition_is_refused(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    # Mutate the stored scope so it no longer matches the captured snapshot.
    from sqlalchemy import select

    async with session_factory() as session:
        row = await session.scalar(select(ToolDefinition).where(ToolDefinition.slug == TOOL_SLUG))
        row.resource_scope = {"tool_name": "get_user", "schema_hash": "0" * 64}
        await session.commit()
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "tool_definition_changed"
    spy.assert_not_awaited()


async def test_mutated_remote_name_is_refused(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    tool = _tool(_definition(resource_scope={"tool_name": "other_tool", "schema_hash": HASH}))
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await tool.ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "tool_definition_changed"
    spy.assert_not_awaited()


async def test_rotated_credentials_are_used(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    async with session_factory() as session:
        from sqlalchemy import select

        secret = await session.scalar(select(Secret))
        secret.credentials_encrypted = encrypt_credentials({"bearer_token": "tok-rotated"})
        await session.commit()
    seen = {}

    async def fake_call(connector, credentials, **kwargs):
        seen["credentials"] = credentials
        return {"ok": True, "content": []}

    monkeypatch.setattr(mcp_service, "call_remote_tool", fake_call)
    await _tool().ainvoke({"q": "x"})
    assert seen["credentials"]["bearer_token"] == "tok-rotated"


async def test_remote_timeout_returns_timeout_envelope(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    monkeypatch.setattr(
        mcp_service,
        "call_remote_tool",
        AsyncMock(side_effect=mcp_service.McpCallError("timeout", "The MCP request timed out.")),
    )
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "timeout"


async def test_cancellation_propagates_without_replay(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    spy = AsyncMock(side_effect=asyncio.CancelledError())
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)

    with pytest.raises(asyncio.CancelledError):
        await _tool().ainvoke({"q": "x"})
    assert spy.await_count == 1


async def test_foreign_tenant_secret_is_refused(session_factory, monkeypatch):
    """A local connector bound to another tenant's secret must refuse to
    decrypt or call, even though the connector row belongs to this tenant."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        secret = Secret(
            slug="foreign-mcp-secret",
            name="Foreign",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": "x"}),
            tenant_id=OTHER_TENANT,
        )
        connector = Connector(
            slug="acme-mcp",
            name="Acme MCP",
            connector_type="mcp",
            secret=secret,
            config={"url": ENDPOINT, "enabled": True},
            tenant_id=DEFAULT_TEST_TENANT,
        )
        tool = ToolDefinition(
            slug=TOOL_SLUG,
            name="Get user",
            description="Get a user.",
            handler_key="mcp_tool",
            connector_slug="acme-mcp",
            resource_scope={"tool_name": "get_user", "schema_hash": HASH},
            input_schema={"json_schema": SCHEMA},
            category="MCP",
            read_only=False,
            is_enabled=True,
            tenant_id=DEFAULT_TEST_TENANT,
        )
        session.add_all([secret, connector, tool])
        await session.commit()

    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "invalid_credentials"
    spy.assert_not_awaited()


async def _seed_public(session_factory, *, connector_slug="public-mcp", connector_tenant=DEFAULT_TEST_TENANT, tool_tenant=DEFAULT_TEST_TENANT, tool_slug=TOOL_SLUG):
    """Seed a public MCP connector (no Secret row at all) plus its tool."""
    async with session_factory() as session:
        connector = Connector(
            slug=connector_slug,
            name="Public MCP",
            connector_type="mcp",
            config={"url": ENDPOINT, "enabled": True, "auth_type": "none"},
            tenant_id=connector_tenant,
        )
        tool = ToolDefinition(
            slug=tool_slug,
            name="Get user",
            description="Get a user.",
            handler_key="mcp_tool",
            connector_slug=connector_slug,
            resource_scope={"tool_name": "get_user", "schema_hash": HASH},
            input_schema={"json_schema": SCHEMA, "fields": [{"name": "q", "description": ""}]},
            category="MCP",
            read_only=False,
            is_enabled=True,
            tenant_id=tool_tenant,
        )
        session.add_all([connector, tool])
        await session.commit()


async def test_public_connector_calls_without_any_secret(session_factory, monkeypatch):
    """A public MCP connector has no Secret row; the call resolves empty
    credentials without decrypting anything."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed_public(session_factory)
    seen = {}

    async def fake_call(connector, credentials, **kwargs):
        seen["credentials"] = credentials
        return {"ok": True, "content": [{"type": "text", "text": "hi"}]}

    monkeypatch.setattr(mcp_service, "call_remote_tool", fake_call)
    tool = make_mcp_tool(TOOL_SLUG, "public-mcp", _definition())
    out = json.loads(await tool.ainvoke({"q": "ada"}))

    assert out["ok"] is True
    assert seen["credentials"] == {}


async def test_missing_public_connector_is_refused(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        session.add(ToolDefinition(
            slug=TOOL_SLUG,
            name="Get user",
            description="Get a user.",
            handler_key="mcp_tool",
            connector_slug="ghost-mcp",
            resource_scope={"tool_name": "get_user", "schema_hash": HASH},
            input_schema={"json_schema": SCHEMA},
            category="MCP",
            read_only=False,
            is_enabled=True,
            tenant_id=DEFAULT_TEST_TENANT,
        ))
        await session.commit()
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    tool = make_mcp_tool(TOOL_SLUG, "ghost-mcp", _definition())
    out = json.loads(await tool.ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "unavailable"
    spy.assert_not_awaited()


async def test_foreign_tenant_public_connector_is_refused(session_factory, monkeypatch):
    """Even without a secret to steal, a public connector under another
    tenant must never resolve for this tenant's calls."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed_public(session_factory, connector_tenant=OTHER_TENANT)
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    tool = make_mcp_tool(TOOL_SLUG, "public-mcp", _definition())
    out = json.loads(await tool.ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "unavailable"
    spy.assert_not_awaited()


async def test_deleted_tool_definition_is_refused(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _seed(session_factory)
    from sqlalchemy import delete

    async with session_factory() as session:
        await session.execute(delete(ToolDefinition).where(ToolDefinition.slug == TOOL_SLUG))
        await session.commit()
    spy = AsyncMock()
    monkeypatch.setattr(mcp_service, "call_remote_tool", spy)
    out = json.loads(await _tool().ainvoke({"q": "x"}))
    assert out["ok"] is False and out["error"] == "disabled"
    spy.assert_not_awaited()
