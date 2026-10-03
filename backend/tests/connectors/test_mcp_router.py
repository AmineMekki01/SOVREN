"""Admin router tests for MCP connector discovery and tool import."""

import re
import uuid

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.domains.connectors.services import mcp as mcp_service
from app.domains.connectors.services.credentials import encrypt_credentials
from app.domains.connectors.routers.mcp import suggest_mcp_tool_slug
from app.models import Connector, Secret, ToolDefinition
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio

ENDPOINT = "https://mcp.example.com/mcp"
FAKE_TENANT_B = uuid.UUID("00000000-0000-0000-0000-000000000099")


@pytest.fixture(autouse=True)
def _no_mcp_network(monkeypatch):
    """Connector create/update performs a bounded DNS check; stub it so the
    tests never resolve real names. Discovery itself is patched per test."""
    async def _ok(url):
        return None

    monkeypatch.setattr(mcp_service, "validate_mcp_endpoint_dns", _ok)


async def _create_mcp_secret(client, admin_headers, slug="mcp-secret") -> str:
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": "MCP Secret",
            "secret_type": "mcp",
            "credentials": {"bearer_token": "tok-abc"},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _create_mcp_connector(client, admin_headers, slug="acme-mcp", secret_slug="mcp-secret") -> dict:
    secret_id = await _create_mcp_secret(client, admin_headers, slug=secret_slug)
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": "Acme MCP",
            "connector_type": "mcp",
            "secret_id": secret_id,
            "config": {"url": ENDPOINT},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _discovered(name="get_user", schema=None, **kwargs):
    return mcp_service.DiscoveredTool(
        name=name,
        description=f"Tool {name}",
        input_schema=schema or {"type": "object", "properties": {"q": {"type": "string"}}},
        output_schema=kwargs.pop("output_schema", None),
        read_only_hint=kwargs.pop("read_only_hint", False),
        title=kwargs.pop("title", None),
        supported=kwargs.pop("supported", True),
        reason=kwargs.pop("reason", None),
    )


def _patch_discovery(monkeypatch, tools):
    async def fake(connector, credentials, **kwargs):
        return tools

    monkeypatch.setattr(mcp_service, "discover_tools", fake)


def _import_body(tools, *names, acknowledge=True):
    """Build a valid import request, passing each selected tool's reviewed
    schema hash (or a well-formed dummy for names the server never offered)."""
    by_name = {t.name: t for t in tools}
    return {
        "tool_names": list(names),
        "acknowledge_risks": acknowledge,
        "schema_hashes": {
            name: (
                mcp_service.tool_schema_hash(by_name[name].input_schema, by_name[name].output_schema)
                if name in by_name
                else "0" * 64
            )
            for name in names
        },
    }


async def test_mcp_discovery_requires_admin(client, auth_headers):
    res = await client.get("/api/admin/connectors/acme-mcp/mcp-tools", headers=auth_headers)
    assert res.status_code == 403


async def test_mcp_import_requires_admin(client, auth_headers):
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=auth_headers,
        json={"tool_names": ["x"], "acknowledge_risks": True,
              "schema_hashes": {"x": "0" * 64}},
    )
    assert res.status_code == 403


async def test_mcp_discovery_404_for_unknown_connector(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    res = await client.get("/api/admin/connectors/nope/mcp-tools", headers=admin_headers)
    assert res.status_code == 404


async def test_mcp_discovery_rejects_non_mcp_connector(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    res_secret = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "s3s", "name": "S3", "secret_type": "s3",
              "credentials": {"access_key": "a", "secret_key": "b", "region": "eu-west-3"}},
    )
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "s3-conn", "name": "S3", "connector_type": "s3", "secret_id": res_secret.json()["id"]},
    )
    assert res.status_code == 201
    res = await client.get("/api/admin/connectors/s3-conn/mcp-tools", headers=admin_headers)
    assert res.status_code == 404


async def test_mcp_connector_hidden_from_other_tenant(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        session.add(Secret(
            slug="foreign-secret",
            name="Foreign",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": "x"}),
            tenant_id=FAKE_TENANT_B,
        ))
        session.add(Connector(
            slug="foreign-mcp",
            name="Foreign MCP",
            connector_type="mcp",
            tenant_id=FAKE_TENANT_B,
            config={"url": ENDPOINT, "enabled": True},
        ))
        await session.commit()
    res = await client.get("/api/admin/connectors/foreign-mcp/mcp-tools", headers=admin_headers)
    assert res.status_code == 404


async def test_discovery_returns_supported_and_imported_flags(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    _patch_discovery(monkeypatch, [
        _discovered("get_user", read_only_hint=True),
        _discovered("bad_tool", supported=False, reason="unsupported schema keyword: $ref"),
    ])
    res = await client.get("/api/admin/connectors/acme-mcp/mcp-tools", headers=admin_headers)
    assert res.status_code == 200, res.text
    tools = {t["name"]: t for t in res.json()}
    assert tools["get_user"]["supported"] is True
    assert tools["get_user"]["read_only_hint"] is True
    assert tools["get_user"]["suggested_slug"].startswith("mcp-acme-mcp-")
    assert tools["get_user"]["schema_hash"] == mcp_service.tool_schema_hash(
        {"type": "object", "properties": {"q": {"type": "string"}}}, None
    )
    assert tools["bad_tool"]["supported"] is False
    assert "$ref" in tools["bad_tool"]["reason"]
    assert tools["bad_tool"]["schema_hash"] is None


async def test_import_creates_bound_tool_definitions(client, admin_headers, monkeypatch, session_factory):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [
        _discovered("get_user", title="Get User", read_only_hint=True),
        _discovered("other_tool"),
    ]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["imported"]) == 1
    slug = body["imported"][0]["slug"]

    async with session_factory() as session:
        tool = await session.scalar(select(ToolDefinition).where(ToolDefinition.slug == slug))
        assert tool is not None
        assert tool.handler_key == "mcp_tool"
        assert tool.connector_slug == "acme-mcp"
        assert tool.resource_scope["tool_name"] == "get_user"
        assert len(tool.resource_scope["schema_hash"]) == 64
        assert tool.input_schema["json_schema"]["properties"]["q"]["type"] == "string"
        # Server's untrusted read_only hint never authorizes read_only=True.
        assert tool.read_only is False
        assert tool.is_enabled is True
        assert tool.category == "MCP"
        assert tool.name == "Get User"


async def test_import_requires_acknowledgement(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user", acknowledge=False),
    )
    assert res.status_code == 422


async def test_import_rejects_missing_and_unsupported_tools(client, admin_headers, monkeypatch, session_factory):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [
        _discovered("good"),
        _discovered("broken", supported=False, reason="unsupported schema keyword: $ref"),
    ]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "ghost"),
    )
    assert res.status_code == 422
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "broken"),
    )
    assert res.status_code == 422
    async with session_factory() as session:
        count = await session.scalar(select(ToolDefinition.id))
        assert count is None


async def test_import_rejects_duplicate_names(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user", "get_user"),
    )
    assert res.status_code == 422


async def test_import_requires_reviewed_hash_map(client, admin_headers, monkeypatch):
    """schema_hashes must cover exactly the selected tools with 64-hex
    values; anything else is a malformed request, never an import."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    reviewed = _import_body(tools, "get_user")["schema_hashes"]
    url = "/api/admin/connectors/acme-mcp/mcp-tools/import"
    bad_bodies = [
        {"tool_names": ["get_user"], "acknowledge_risks": True},
        {"tool_names": ["get_user"], "acknowledge_risks": True, "schema_hashes": {}},
        {"tool_names": ["get_user"], "acknowledge_risks": True,
         "schema_hashes": {**reviewed, "extra": "0" * 64}},
        {"tool_names": ["get_user"], "acknowledge_risks": True,
         "schema_hashes": {"get_user": "nothex"}},
        {"tool_names": ["get_user"], "acknowledge_risks": True,
         "schema_hashes": {"get_user": "A" * 64}},
        {"tool_names": ["get_user"], "acknowledge_risks": True,
         "schema_hashes": {"get_user": 42}},
    ]
    for body in bad_bodies:
        res = await client.post(url, headers=admin_headers, json=body)
        assert res.status_code == 422, res.text


async def test_import_rejects_stale_reviewed_schema(client, admin_headers, monkeypatch, session_factory):
    """Discovery-to-import TOCTOU: the admin reviewed catalog A (GET) but the
    server now advertises schema B, so the import must fail closed."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    _patch_discovery(monkeypatch, [_discovered("get_user")])
    res = await client.get("/api/admin/connectors/acme-mcp/mcp-tools", headers=admin_headers)
    reviewed_hash = res.json()[0]["schema_hash"]

    _patch_discovery(monkeypatch, [
        _discovered("get_user", schema={"type": "object", "properties": {"q": {"type": "integer"}}}),
    ])
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json={
            "tool_names": ["get_user"],
            "acknowledge_risks": True,
            "schema_hashes": {"get_user": reviewed_hash},
        },
    )
    assert res.status_code == 409
    assert res.json()["detail"] == (
        "The remote tool schemas changed. Refresh discovery and review before importing."
    )
    async with session_factory() as session:
        assert await session.scalar(select(ToolDefinition.id)) is None


async def test_reimport_same_schema_returns_existing(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    first = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    second = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert second.status_code == 200
    assert second.json()["imported"] == []
    assert second.json()["already_imported"][0]["slug"] == first.json()["imported"][0]["slug"]


async def test_reimport_schema_drift_conflicts(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    # The server now advertises a different schema for the same tool; the
    # admin re-reviewed (fresh hash) but the stored binding still conflicts.
    changed = [
        _discovered("get_user", schema={"type": "object", "properties": {"q": {"type": "integer"}}}),
    ]
    _patch_discovery(monkeypatch, changed)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(changed, "get_user"),
    )
    assert res.status_code == 409
    assert "get_user" in res.json()["detail"]


async def test_import_slug_collision_rejects_whole_batch(client, admin_headers, monkeypatch, session_factory):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    colliding_slug = suggest_mcp_tool_slug("acme-mcp", "get_user")
    async with session_factory() as session:
        session.add(ToolDefinition(
            slug=colliding_slug,
            name="Unrelated",
            description="Unrelated tool",
            handler_key="web_search",
            category="General",
            read_only=True,
        ))
        await session.commit()
    tools = [_discovered("get_user"), _discovered("other")]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user", "other"),
    )
    assert res.status_code == 409
    async with session_factory() as session:
        assert await session.scalar(
            select(ToolDefinition).where(ToolDefinition.slug == suggest_mcp_tool_slug("acme-mcp", "other"))
        ) is None


async def test_import_is_audited(client, admin_headers, monkeypatch, session_factory):
    from app.models.audit_log import AuditLog

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 200
    async with session_factory() as session:
        entry = await session.scalar(select(AuditLog).where(AuditLog.action == "mcp_tool.import"))
        assert entry is not None
        assert entry.target_id == "acme-mcp"


async def test_import_refreshes_runtime(client, admin_headers, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    runtime = MagicMock()
    runtime.refresh_graph = AsyncMock()
    from app.main import app as fastapi_app

    monkeypatch.setattr(fastapi_app.state, "runtime", runtime, raising=False)
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 200
    runtime.refresh_graph.assert_awaited_once()


async def test_mcp_secret_value_never_returned(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_secret(client, admin_headers)
    res = await client.get("/api/admin/secrets/mcp-secret", headers=admin_headers)
    assert res.status_code == 200
    assert "tok-abc" not in res.text
    listed = await client.get("/api/admin/secrets", headers=admin_headers)
    assert "tok-abc" not in listed.text


async def test_mcp_secret_validation(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    for bad in ("", "   ", "tok\nnewline", "t" * 2001, "tok\u00e9n", "tok\tab"):
        res = await client.post(
            "/api/admin/secrets",
            headers=admin_headers,
            json={"slug": f"mcp-bad-{len(bad)}", "name": "Bad", "secret_type": "mcp",
                  "credentials": {"bearer_token": bad}},
        )
        assert res.status_code == 400, (bad, res.text)


async def test_mcp_connector_create_rejects_foreign_tenant_secret(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        foreign = Secret(
            slug="foreign-secret",
            name="Foreign",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": "x"}),
            tenant_id=FAKE_TENANT_B,
        )
        session.add(foreign)
        await session.commit()
        foreign_id = foreign.id

    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": "acme-mcp",
            "name": "Acme MCP",
            "connector_type": "mcp",
            "secret_id": str(foreign_id),
            "config": {"url": ENDPOINT},
        },
    )
    assert res.status_code == 404


async def test_discovery_refuses_connector_with_foreign_secret(client, admin_headers, session_factory, monkeypatch):
    """A local connector secretly bound to another tenant's secret must fail
    before any remote call, even though the connector row is ours."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        secret = Secret(
            slug="foreign-secret",
            name="Foreign",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": "x"}),
            tenant_id=FAKE_TENANT_B,
        )
        session.add(Connector(
            slug="acme-mcp",
            name="Acme MCP",
            connector_type="mcp",
            secret=secret,
            tenant_id=DEFAULT_TEST_TENANT,
            config={"url": ENDPOINT, "enabled": True},
        ))
        session.add(secret)
        await session.commit()

    spy_called = False

    async def fake(connector, credentials, **kwargs):
        nonlocal spy_called
        spy_called = True
        return []

    monkeypatch.setattr(mcp_service, "discover_tools", fake)
    res = await client.get("/api/admin/connectors/acme-mcp/mcp-tools", headers=admin_headers)
    assert res.status_code == 422
    assert spy_called is False


async def test_import_commit_conflict_returns_409(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    tools = [_discovered("get_user")]
    _patch_discovery(monkeypatch, tools)

    async def fake_commit(self):
        raise IntegrityError("INSERT INTO tool_definitions", {}, Exception("duplicate slug"))

    monkeypatch.setattr(AsyncSession, "commit", fake_commit)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 409

    async with session_factory() as session:
        assert await session.scalar(
            select(ToolDefinition).where(ToolDefinition.slug == suggest_mcp_tool_slug("acme-mcp", "get_user"))
        ) is None


async def test_test_connection_runs_one_discovery(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    calls = []

    async def fake(connector, credentials, **kwargs):
        calls.append(credentials)
        return [_discovered("get_user")]

    monkeypatch.setattr(mcp_service, "discover_tools", fake)
    res = await client.post("/api/admin/connectors/acme-mcp/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert calls == [{"bearer_token": "tok-abc"}]


async def test_test_connection_maps_mcp_failure_to_safe_result(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)

    async def fake(connector, credentials, **kwargs):
        raise mcp_service.McpCallError("auth", "The MCP server rejected the credentials.")

    monkeypatch.setattr(mcp_service, "discover_tools", fake)
    res = await client.post("/api/admin/connectors/acme-mcp/test", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["detail"] == "The MCP server rejected the credentials."
    assert body["code"] == "auth"
    assert "tok-abc" not in res.text


async def test_import_preserves_full_property_names(client, admin_headers, monkeypatch, session_factory):
    """Property names are the exact argument keys the remote schema declares;
    they must survive import untruncated in both the stored schema and the
    fields preview, or workflow named inputs would send wrong keys."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    long_name = "p" * 129
    schema = {
        "type": "object",
        "properties": {long_name: {"type": "string", "description": "d" * 600}},
    }
    tools = [_discovered("get_user", schema=schema)]
    _patch_discovery(monkeypatch, tools)
    res = await client.post(
        "/api/admin/connectors/acme-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 200, res.text
    slug = res.json()["imported"][0]["slug"]
    async with session_factory() as session:
        tool = await session.scalar(select(ToolDefinition).where(ToolDefinition.slug == slug))
        assert long_name in tool.input_schema["json_schema"]["properties"]
        field = tool.input_schema["fields"][0]
        assert field["name"] == long_name
        assert len(field["description"]) == 500


async def test_suggested_slug_stays_within_provider_limit():
    for connector_slug in ("acme-mcp", "acme-" + "x" * 50):
        for remote in ("get_user", "Weird Tool!! Name", "n" * 200):
            slug = suggest_mcp_tool_slug(connector_slug, remote)
            assert len(slug) <= 64
            assert re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug)
            assert len(slug.replace("-", "_")) <= 64


async def test_suggested_slug_distinct_for_truncated_connector_prefixes():
    base = "acme-" + "x" * 40
    assert suggest_mcp_tool_slug(base, "get_user") != suggest_mcp_tool_slug(base + "-other", "get_user")
    # Same connector and remote name are stable across calls.
    assert suggest_mcp_tool_slug("acme-mcp", "get_user") == suggest_mcp_tool_slug("acme-mcp", "get_user")


async def _create_public_mcp_connector(client, admin_headers, slug="public-mcp") -> dict:
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": "Public MCP",
            "connector_type": "mcp",
            "secret_id": None,
            "config": {"url": ENDPOINT, "auth_type": "none"},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_public_connector_creates_without_secret(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    body = await _create_public_mcp_connector(client, admin_headers)
    assert body["secret_id"] is None
    assert body["config"]["auth_type"] == "none"
    assert body["config"]["url"] == ENDPOINT


async def test_mcp_connector_without_config_is_rejected(client, admin_headers, session_factory, monkeypatch):
    """A valid secret must not hide a missing MCP config: the schema rejects
    before the router ever reads config['url']."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_mcp_secret(client, admin_headers)
    for payload_extra in ({}, {"config": None}):
        res = await client.post(
            "/api/admin/connectors",
            headers=admin_headers,
            json={
                "slug": "acme-mcp",
                "name": "Acme MCP",
                "connector_type": "mcp",
                "secret_id": secret_id,
                **payload_extra,
            },
        )
        assert res.status_code == 422, (payload_extra, res.text)
    async with session_factory() as session:
        assert await session.scalar(select(Connector.id)) is None


async def test_bearer_connector_without_secret_is_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    for config in ({"url": ENDPOINT}, {"url": ENDPOINT, "auth_type": "bearer"}):
        res = await client.post(
            "/api/admin/connectors",
            headers=admin_headers,
            json={
                "slug": "acme-mcp",
                "name": "Acme MCP",
                "connector_type": "mcp",
                "config": config,
            },
        )
        assert res.status_code == 422, (config, res.text)


async def test_non_mcp_connector_without_secret_is_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "s3-conn", "name": "S3", "connector_type": "s3", "secret_id": None},
    )
    assert res.status_code == 422


async def test_public_connector_with_secret_is_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_mcp_secret(client, admin_headers)
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": "acme-mcp",
            "name": "Acme MCP",
            "connector_type": "mcp",
            "secret_id": secret_id,
            "config": {"url": ENDPOINT, "auth_type": "none"},
        },
    )
    assert res.status_code == 422


async def test_public_discovery_import_and_test_use_empty_credentials(
    client, admin_headers, monkeypatch, session_factory
):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_public_mcp_connector(client, admin_headers, slug="public-mcp")
    seen = []

    async def fake(connector, credentials, **kwargs):
        seen.append(credentials)
        return [_discovered("get_user")]

    monkeypatch.setattr(mcp_service, "discover_tools", fake)

    res = await client.get("/api/admin/connectors/public-mcp/mcp-tools", headers=admin_headers)
    assert res.status_code == 200, res.text
    assert res.json()[0]["name"] == "get_user"
    assert seen == [{}]

    seen.clear()
    tools = [_discovered("get_user")]
    res = await client.post(
        "/api/admin/connectors/public-mcp/mcp-tools/import",
        headers=admin_headers,
        json=_import_body(tools, "get_user"),
    )
    assert res.status_code == 200, res.text
    assert len(res.json()["imported"]) == 1
    assert seen == [{}]

    seen.clear()
    res = await client.post("/api/admin/connectors/public-mcp/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert seen == [{}]


async def test_patch_bearer_to_public_unlinks_but_keeps_secret(
    client, admin_headers, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    created = await _create_mcp_connector(client, admin_headers)
    secret_id = created["secret_id"]

    res = await client.patch(
        "/api/admin/connectors/acme-mcp",
        headers=admin_headers,
        json={"config": {"url": ENDPOINT, "enabled": True, "auth_type": "none"}},
    )
    assert res.status_code == 200, res.text
    assert res.json()["secret_id"] is None
    assert res.json()["config"]["auth_type"] == "none"

    async with session_factory() as session:
        conn = await session.scalar(select(Connector).where(Connector.slug == "acme-mcp"))
        assert conn.secret_id is None
        # Unlinking must never delete the vault record.
        assert await session.scalar(select(Secret).where(Secret.id == uuid.UUID(secret_id))) is not None


async def test_patch_public_to_bearer_requires_same_tenant_secret(
    client, admin_headers, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_public_mcp_connector(client, admin_headers)

    res = await client.patch(
        "/api/admin/connectors/public-mcp",
        headers=admin_headers,
        json={"config": {"url": ENDPOINT, "enabled": True, "auth_type": "bearer"}},
    )
    assert res.status_code == 422

    async with session_factory() as session:
        foreign = Secret(
            slug="foreign-secret",
            name="Foreign",
            secret_type="mcp",
            credentials_encrypted=encrypt_credentials({"bearer_token": "x"}),
            tenant_id=FAKE_TENANT_B,
        )
        session.add(foreign)
        await session.commit()
        foreign_id = foreign.id

    res = await client.patch(
        "/api/admin/connectors/public-mcp",
        headers=admin_headers,
        json={
            "config": {"url": ENDPOINT, "enabled": True, "auth_type": "bearer"},
            "secret_id": str(foreign_id),
        },
    )
    assert res.status_code == 404

    secret_id = await _create_mcp_secret(client, admin_headers)
    res = await client.patch(
        "/api/admin/connectors/public-mcp",
        headers=admin_headers,
        json={
            "config": {"url": ENDPOINT, "enabled": True, "auth_type": "bearer"},
            "secret_id": secret_id,
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["secret_id"] == secret_id
    assert res.json()["config"]["auth_type"] == "bearer"


async def test_patch_bearer_secret_null_and_public_with_secret_rejected(
    client, admin_headers, monkeypatch
):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)

    # Explicitly clearing the secret on a bearer connector is rejected.
    res = await client.patch(
        "/api/admin/connectors/acme-mcp",
        headers=admin_headers,
        json={"secret_id": None},
    )
    assert res.status_code == 422

    # Supplying a secret while staying public is rejected.
    res = await client.patch(
        "/api/admin/connectors/acme-mcp",
        headers=admin_headers,
        json={"config": {"url": ENDPOINT, "enabled": True, "auth_type": "none"}},
    )
    assert res.status_code == 200, res.text
    secret_id = await _create_mcp_secret(client, admin_headers, slug="other-secret")
    res = await client.patch(
        "/api/admin/connectors/acme-mcp",
        headers=admin_headers,
        json={
            "secret_id": secret_id,
            "config": {"url": ENDPOINT, "enabled": True, "auth_type": "none"},
        },
    )
    assert res.status_code == 422


async def test_patch_name_only_normalizes_legacy_and_rejects_malformed(
    client, admin_headers, session_factory, monkeypatch
):
    """Every MCP PATCH re-validates the effective stored config: a legacy
    row normalizes to bearer, a tampered row fails closed."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_mcp_secret(client, admin_headers)
    async with session_factory() as session:
        session.add(Connector(
            slug="legacy-mcp",
            name="Legacy MCP",
            connector_type="mcp",
            secret_id=uuid.UUID(secret_id),
            tenant_id=DEFAULT_TEST_TENANT,
            config={"url": ENDPOINT, "enabled": True},
        ))
        session.add(Connector(
            slug="bad-mcp",
            name="Bad MCP",
            connector_type="mcp",
            secret_id=uuid.UUID(secret_id),
            tenant_id=DEFAULT_TEST_TENANT,
            config={"url": ENDPOINT, "enabled": True, "auth_type": "bogus"},
        ))
        await session.commit()

    res = await client.patch(
        "/api/admin/connectors/legacy-mcp", headers=admin_headers, json={"name": "Renamed"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["config"]["auth_type"] == "bearer"
    assert res.json()["secret_id"] == secret_id

    res = await client.patch(
        "/api/admin/connectors/bad-mcp", headers=admin_headers, json={"name": "Renamed"},
    )
    assert res.status_code == 422


async def test_patch_name_only_keeps_public_mode(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_public_mcp_connector(client, admin_headers)
    res = await client.patch(
        "/api/admin/connectors/public-mcp", headers=admin_headers, json={"name": "Renamed"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["secret_id"] is None
    assert res.json()["config"]["auth_type"] == "none"


async def test_patch_explicit_null_config_is_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_mcp_connector(client, admin_headers)
    res = await client.patch(
        "/api/admin/connectors/acme-mcp", headers=admin_headers, json={"config": None},
    )
    assert res.status_code == 422


async def test_stored_public_connector_with_secret_ref_fails_closed(
    client, admin_headers, session_factory, monkeypatch
):
    """A tampered row that is both public and secret-linked is rejected
    before any decryption or network call."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_mcp_secret(client, admin_headers)
    async with session_factory() as session:
        session.add(Connector(
            slug="tampered-mcp",
            name="Tampered MCP",
            connector_type="mcp",
            secret_id=uuid.UUID(secret_id),
            tenant_id=DEFAULT_TEST_TENANT,
            config={"url": ENDPOINT, "enabled": True, "auth_type": "none"},
        ))
        await session.commit()

    spy_called = False

    async def fake(connector, credentials, **kwargs):
        nonlocal spy_called
        spy_called = True
        return []

    monkeypatch.setattr(mcp_service, "discover_tools", fake)
    res = await client.get("/api/admin/connectors/tampered-mcp/mcp-tools", headers=admin_headers)
    assert res.status_code == 422
    assert spy_called is False
