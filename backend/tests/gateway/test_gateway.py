import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from unittest.mock import AsyncMock, MagicMock

from app.domains.agents.api_keys import generate_api_key, hash_api_key, is_api_key

pytestmark = pytest.mark.asyncio

CREDS = {"email": "admin@example.com", "password": "password123"}


async def _login(client):
    res = await client.post("/api/auth/login", json=CREDS)
    return res.json()["access_token"]


async def _ensure_published_agent(session_factory, tenant_id, slug="test-agent"):
    """Create and publish an agent so an API key can be scoped to it."""
    from app.models import AgentSettings
    from datetime import UTC, datetime

    async with session_factory() as session:
        agent = AgentSettings(
            slug=slug,
            name="Test Agent",
            description="A test agent",
            is_published=True,
            published_at=datetime.now(UTC),
        )
        session.add(agent)
        await session.commit()
        return slug


def _gateway_key(user_id: uuid.UUID, *, tenant_id: uuid.UUID) -> SimpleNamespace:
    """Minimal API-key identity for conversation-ownership unit tests."""
    return SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        created_by=user_id,
        agent_slug="test-agent",
    )


async def test_gateway_reuses_only_own_api_conversation_and_audits_lifecycle(
    create_test_user, session_factory,
):
    from app.domains.gateway.routers.gateway import _ensure_conversation
    from app.models import AuditLog

    owner = await create_test_user("gateway-owner@example.com", "password123", role="admin")
    key = _gateway_key(owner.id, tenant_id=owner.tenant_id)

    async with session_factory() as db:
        created = await _ensure_conversation(None, key, db)
        reused = await _ensure_conversation(created.id, key, db)

        events = list((await db.scalars(
            select(AuditLog).where(AuditLog.target_id == str(created.id)).order_by(AuditLog.created_at)
        )).all())

    assert created.id == reused.id
    assert created.user_id == owner.id
    assert created.channel == "api"
    assert [event.action for event in events] == [
        "gateway.conversation.create", "gateway.conversation.reuse",
    ]
    assert all(event.extra["api_key_id"] == str(key.id) for event in events)


async def test_gateway_rejects_another_users_same_tenant_conversation(
    create_test_user, session_factory,
):
    from app.domains.gateway.routers.gateway import _ensure_conversation
    from app.models import Conversation

    owner = await create_test_user("gateway-owner@example.com", "password123", role="admin")
    other = await create_test_user("gateway-other@example.com", "password123", role="user")
    assert owner.tenant_id == other.tenant_id
    async with session_factory() as db:
        other_conversation = Conversation(
            tenant_id=other.tenant_id, user_id=other.id, channel="api"
        )
        db.add(other_conversation)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await _ensure_conversation(
                other_conversation.id,
                _gateway_key(owner.id, tenant_id=owner.tenant_id),
                db,
            )

    assert exc.value.status_code == 404


@pytest.mark.parametrize("channel", ["chat", "slack"])
async def test_gateway_rejects_own_conversation_from_another_channel(
    channel, create_test_user, session_factory,
):
    from app.domains.gateway.routers.gateway import _ensure_conversation
    from app.models import Conversation

    owner = await create_test_user("gateway-owner@example.com", "password123", role="admin")
    async with session_factory() as db:
        conversation = Conversation(tenant_id=owner.tenant_id, user_id=owner.id, channel=channel)
        db.add(conversation)
        await db.commit()

        with pytest.raises(HTTPException) as exc:
            await _ensure_conversation(
                conversation.id, _gateway_key(owner.id, tenant_id=owner.tenant_id), db
            )

    assert exc.value.status_code == 404


async def test_api_key_generation_and_hashing():
    key = generate_api_key()
    assert key.startswith("sovren_sk_")
    assert len(key) > 20
    assert is_api_key(key)
    assert not is_api_key("some-jwt-token")

    h = hash_api_key(key)
    assert h != key
    assert len(h) == 64


async def test_create_api_key_requires_admin(client, create_test_user):
    await create_test_user(CREDS["email"], CREDS["password"], role="user")
    token = await _login(client)
    res = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "x", "name": "test"},
    )
    assert res.status_code == 403


async def test_create_and_list_api_key(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    res = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "Slack bot"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["key"].startswith("sovren_sk_")
    assert body["agent_slug"] == "test-agent"
    assert body["name"] == "Slack bot"

    listed = await client.get(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["agent_slug"] == "test-agent"
    assert "key" not in listed.json()[0]


async def test_revoke_api_key(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "To revoke"},
    )
    key_id = created.json()["id"]
    plaintext = created.json()["key"]

    res = await client.post(
        f"/api/admin/agent-api-keys/{key_id}/revoke",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    assert res.json()["revoked_at"] is not None

    # Revoked key should fail on the gateway
    invoke = await client.post(
        "/api/gateway/agents/test-agent/invoke",
        headers={"Authorization": f"Bearer {plaintext}"},
        json={"message": "hello"},
    )
    assert invoke.status_code == 401


async def test_invoke_rejects_wrong_agent(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id, slug="agent-a")
    await _ensure_published_agent(session_factory, user.tenant_id, slug="agent-b")
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "agent-a", "name": "Key for A"},
    )
    plaintext = created.json()["key"]

    # Key for agent-a should not invoke agent-b
    res = await client.post(
        "/api/gateway/agents/agent-b/invoke",
        headers={"Authorization": f"Bearer {plaintext}"},
        json={"message": "hello"},
    )
    assert res.status_code == 403


async def test_invoke_without_api_key_fails(client):
    res = await client.post(
        "/api/gateway/agents/test-agent/invoke",
        json={"message": "hello"},
    )
    assert res.status_code == 401
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


async def test_gateway_list_agents(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "List test"},
    )
    plaintext = created.json()["key"]

    res = await client.get(
        "/api/gateway/agents",
        headers={"Authorization": f"Bearer {plaintext}"},
    )
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["slug"] == "test-agent"


async def test_mcp_initialize(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "MCP test"},
    )
    plaintext = created.json()["key"]

    res = await client.post(
        "/api/gateway/mcp",
        headers={"Authorization": f"Bearer {plaintext}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["result"]["protocolVersion"]
    assert body["result"]["capabilities"]["tools"] is not None


async def test_mcp_tools_list(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "MCP tools list"},
    )
    plaintext = created.json()["key"]

    res = await client.post(
        "/api/gateway/mcp",
        headers={"Authorization": f"Bearer {plaintext}"},
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert res.status_code == 200
    tools = res.json()["result"]["tools"]
    assert len(tools) == 1
    assert tools[0]["name"] == "test-agent"
    assert "message" in tools[0]["inputSchema"]["properties"]


async def test_mcp_ping(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "MCP ping"},
    )
    plaintext = created.json()["key"]

    res = await client.post(
        "/api/gateway/mcp",
        headers={"Authorization": f"Bearer {plaintext}"},
        json={"jsonrpc": "2.0", "id": 3, "method": "ping"},
    )
    assert res.status_code == 200
    assert res.json()["result"] == {}


async def test_mcp_without_key_fails(client):
    res = await client.post(
        "/api/gateway/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Valid API key required"


async def test_mcp_rejects_query_key(client, create_test_user, session_factory):
    """MCP keys must never enter server logs through a request URL."""
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)
    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "MCP query key"},
    )

    res = await client.post(
        f"/api/gateway/mcp?key={created.json()['key']}",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Valid API key required"


async def test_mcp_rejects_revoked_header_key(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)
    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "Revoked MCP key"},
    )
    await client.post(
        f"/api/admin/agent-api-keys/{created.json()['id']}/revoke",
        headers={"Authorization": f"Bearer {token}"},
    )

    res = await client.post(
        "/api/gateway/mcp",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid or revoked API key"


async def test_mcp_hides_unpublished_agent(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)
    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "Unpublished MCP agent"},
    )
    from app.models import AgentSettings

    async with session_factory() as session:
        agent = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "test-agent"))
        agent.is_published = False
        await session.commit()

    headers = {"Authorization": f"Bearer {created.json()['key']}"}
    listed = await client.post(
        "/api/gateway/mcp", headers=headers,
        json={"jsonrpc": "2.0", "id": "list-id", "method": "tools/list"},
    )
    called = await client.post(
        "/api/gateway/mcp", headers=headers,
        json={
            "jsonrpc": "2.0", "id": "call-id", "method": "tools/call",
            "params": {"name": "test-agent", "arguments": {"message": "hello"}},
        },
    )

    assert listed.json() == {"jsonrpc": "2.0", "id": "list-id", "result": {"tools": []}}
    assert called.json()["id"] == "call-id"
    assert called.json()["error"]["data"]["code"] == "agent_unavailable"


@pytest.mark.parametrize(
    ("body", "rpc_code"),
    [
        ([], -32600),
        ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": []}, -32602),
        ({"jsonrpc": "2.0", "id": 1, "method": "unknown"}, -32601),
        ({"jsonrpc": "2.0", "id": "call-id", "method": "tools/call", "params": {"name": 1}}, -32602),
        ({"jsonrpc": "2.0", "id": "call-id", "method": "tools/call", "params": {"name": "test-agent", "arguments": []}}, -32602),
    ],
)
async def test_mcp_returns_protocol_errors_with_request_id(
    client, create_test_user, session_factory, body, rpc_code,
):
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)
    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "test-agent", "name": "MCP validation"},
    )

    res = await client.post(
        "/api/gateway/mcp",
        headers={"Authorization": f"Bearer {created.json()['key']}"},
        json=body,
    )

    assert res.status_code == 400
    payload = res.json()
    assert payload["jsonrpc"] == "2.0"
    assert payload["error"]["code"] == rpc_code
    assert payload["error"]["data"]["code"] == "invalid_request"
    if isinstance(body, dict) and body.get("id") is not None:
        assert payload["id"] == body["id"]


@pytest.mark.pg
async def test_mcp_agent_lookup_isolated_by_tenant_under_rls(pg_session_factory, monkeypatch):
    """Duplicate agent slugs resolve only in the API key's tenant session."""
    import uuid
    from datetime import UTC, datetime

    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.gateway.routers.mcp import _get_agent
    from app.models import AgentApiKey, AgentSettings, Tenant

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)
    tenant_a, tenant_b = Tenant(slug="mcp-a", name="MCP A"), Tenant(slug="mcp-b", name="MCP B")
    async with pg_session_factory() as session:
        session.add_all([tenant_a, tenant_b])
        await session.flush()
        session.add_all([
            AgentSettings(tenant_id=tenant_a.id, slug="same-slug", name="Agent A", is_published=True, published_at=datetime.now(UTC)),
            AgentSettings(tenant_id=tenant_b.id, slug="same-slug", name="Agent B", is_published=True, published_at=datetime.now(UTC)),
        ])
        await session.commit()

    key_b = AgentApiKey(
        tenant_id=tenant_b.id, agent_slug="same-slug", key_hash="b" * 64, name="B", created_by=uuid.uuid4()
    )

    token = set_current_tenant(tenant_b.id)
    try:
        async with db_session.tenant_scoped_session() as scoped_db:
            agent = await _get_agent(key_b, scoped_db)
    finally:
        reset_current_tenant(token)

    assert agent is not None
    assert agent.name == "Agent B"


@pytest.mark.pg
async def test_gateway_conversation_is_hidden_across_tenants_under_rls(pg_session_factory, monkeypatch):
    """A UUID from another tenant must look exactly like a missing conversation."""
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.gateway.routers.gateway import _ensure_conversation
    from app.models import Conversation, Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)
    tenant_a = Tenant(slug="gateway-conversation-a", name="Gateway Conversation A")
    tenant_b = Tenant(slug="gateway-conversation-b", name="Gateway Conversation B")
    async with pg_session_factory() as session:
        session.add_all([tenant_a, tenant_b])
        await session.flush()
        owner_a = User(
            tenant_id=tenant_a.id, email="gateway-owner-a@example.com", password_hash="test"
        )
        owner_b = User(
            tenant_id=tenant_b.id, email="gateway-owner-b@example.com", password_hash="test"
        )
        session.add_all([owner_a, owner_b])
        await session.flush()
        conversation_b = Conversation(tenant_id=tenant_b.id, user_id=owner_b.id, channel="api")
        session.add(conversation_b)
        await session.commit()

    token = set_current_tenant(tenant_a.id)
    try:
        async with db_session.tenant_scoped_session() as scoped_db:
            with pytest.raises(HTTPException) as exc:
                await _ensure_conversation(
                    conversation_b.id,
                    _gateway_key(owner_a.id, tenant_id=tenant_a.id),
                    scoped_db,
                )
    finally:
        reset_current_tenant(token)

    assert exc.value.status_code == 404


@pytest.mark.parametrize("query", ["", "?redirect=1"])
async def test_document_download_requires_auth(client, query):
    res = await client.get(
        "/api/knowledge/documents/df15ddd7-11c8-5c9d-bf19-5833f6e933f8/download" + query
    )
    assert res.status_code == 401


async def test_document_download_unknown_source_404(client, create_test_user, session_factory, monkeypatch):
    """A missing citation must not require a live Qdrant instance to return 404."""
    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id)
    token = await _login(client)
    fake_rag = MagicMock()
    fake_rag.get_document_payload = AsyncMock(return_value=None)
    monkeypatch.setattr("app.domains.knowledge.routers.documents.get_rag_service", lambda: fake_rag)

    res = await client.get(
        "/api/knowledge/documents/00000000-0000-0000-0000-000000000000/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 404
    fake_rag.get_document_payload.assert_awaited_once_with(
        "00000000-0000-0000-0000-000000000000"
    )


@pytest.mark.parametrize("redirect", [False, True])
async def test_document_download_s3(client, create_test_user, session_factory, monkeypatch, redirect):
    """A source_id resolves to a presigned S3 URL via the download endpoint."""
    from app.core.encryption import EncryptionService
    from app.models import AgentSettings, Connector, KnowledgeSource, Secret

    await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    token = await _login(client)

    async with session_factory() as session:
        secret = Secret(
            slug="s3-creds", name="S3 Creds", secret_type="s3",
            credentials_encrypted=EncryptionService().encrypt('{"access_key":"AKIA","secret_key":"s","region":"eu-west-3"}'),
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="s3-conn", name="S3", connector_type="s3", secret_id=secret.id,
        )
        session.add(connector)
        await session.flush()
        ks = KnowledgeSource(
            slug="hr-docs", name="HR Docs", source_type="s3",
            connector_id=connector.id, status="ready",
        )
        session.add(ks)
        agent = AgentSettings(
            slug="test-agent", name="Test Agent", is_published=True,
            connected_sources=["hr-docs"],
        )
        session.add(agent)
        await session.commit()
        ks_id = str(ks.id)

    fake_rag = MagicMock()
    fake_rag.get_document_payload = AsyncMock(
        return_value={
            "source_type": "s3",
            "s3_bucket": "test-bucket",
            "s3_key": "docs/policy.pdf",
            "file_name": "policy.pdf",
            "knowledge_source_id": ks_id,
        }
    )
    mock_s3 = MagicMock()
    mock_s3.generate_presigned_url.return_value = "https://s3.test/presigned?sig=abc"
    monkeypatch.setattr("app.domains.knowledge.routers.documents.get_rag_service", lambda: fake_rag)
    monkeypatch.setattr("app.domains.knowledge.routers.documents._get_s3_client", lambda creds: mock_s3)

    res = await client.get(
        "/api/knowledge/documents/df15ddd7-11c8-5c9d-bf19-5833f6e933f8/download" + ("?redirect=1" if redirect else ""),
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=False,
    )
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["Referrer-Policy"] == "no-referrer"
    if redirect:
        assert res.status_code == 307
        assert res.headers["location"] == "https://s3.test/presigned?sig=abc"
    else:
        assert res.status_code == 200
        body = res.json()
        assert body["url"] == "https://s3.test/presigned?sig=abc"
        assert body["filename"] == "policy.pdf"
        assert body["content_type"] == "application/pdf"

    # presigned call should set inline disposition for pdf
    call_params = mock_s3.generate_presigned_url.call_args
    assert "inline" in call_params.kwargs["Params"]["ResponseContentDisposition"]


@pytest.mark.parametrize("query", ["", "?redirect=1"])
async def test_document_download_wrong_agent_key_404(
    client, create_test_user, session_factory, monkeypatch, query
):
    """An API key scoped to agent A can't download a doc from agent B's source."""
    from app.core.encryption import EncryptionService
    from app.models import AgentSettings, Connector, KnowledgeSource, Secret

    user = await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    await _ensure_published_agent(session_factory, user.tenant_id, slug="agent-a")
    await _ensure_published_agent(session_factory, user.tenant_id, slug="agent-b")
    token = await _login(client)

    created = await client.post(
        "/api/admin/agent-api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"agent_slug": "agent-a", "name": "Key for A"},
    )
    plaintext = created.json()["key"]

    async with session_factory() as session:
        secret = Secret(
            slug="s3-creds", name="S3 Creds", secret_type="s3",
            credentials_encrypted=EncryptionService().encrypt('{"access_key":"AKIA","secret_key":"s","region":"eu-west-3"}'),
        )
        session.add(secret)
        await session.flush()
        connector = Connector(slug="s3-conn", name="S3", connector_type="s3", secret_id=secret.id)
        session.add(connector)
        await session.flush()
        ks = KnowledgeSource(
            slug="hr-docs", name="HR Docs", source_type="s3",
            connector_id=connector.id, status="ready",
        )
        session.add(ks)
        # agent-b is wired to hr-docs; agent-a is not
        agent_b = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "agent-b"))
        agent_b.connected_sources = ["hr-docs"]
        await session.commit()
        ks_id = str(ks.id)

    fake_rag = MagicMock()
    fake_rag.get_document_payload = AsyncMock(
        return_value={
            "source_type": "s3",
            "s3_bucket": "test-bucket",
            "s3_key": "docs/policy.pdf",
            "file_name": "policy.pdf",
            "knowledge_source_id": ks_id,
        }
    )
    monkeypatch.setattr("app.domains.knowledge.routers.documents.get_rag_service", lambda: fake_rag)

    res = await client.get(
        "/api/knowledge/documents/df15ddd7-11c8-5c9d-bf19-5833f6e933f8/download" + query,
        headers={"Authorization": f"Bearer {plaintext}"},
        follow_redirects=False,
    )
    assert res.status_code == 404


@pytest.mark.parametrize("query", ["", "?redirect=1"])
@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "data:text/html,hello", "ftp://example.com/file",
    "https://user:password@example.com/file", "https://example.com/file\r\nInjected: header",
])
async def test_document_download_rejects_unsafe_destinations(client, create_test_user, monkeypatch, query, url):
    await create_test_user(CREDS["email"], CREDS["password"], role="admin")
    token = await _login(client)
    fake_rag = SimpleNamespace(get_document_payload=AsyncMock(return_value={
        "source_type": "notion", "source_url": url, "title": "Policy",
    }))
    monkeypatch.setattr("app.domains.knowledge.routers.documents.get_rag_service", lambda: fake_rag)
    monkeypatch.setattr("app.domains.knowledge.routers.documents._resolve_knowledge_source", AsyncMock(return_value=SimpleNamespace()))
    response = await client.get(
        "/api/knowledge/documents/df15ddd7-11c8-5c9d-bf19-5833f6e933f8/download" + query,
        headers={"Authorization": f"Bearer {token}"}, follow_redirects=False,
    )
    assert response.status_code == 404
    assert "location" not in response.headers
