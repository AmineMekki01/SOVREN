import pytest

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
    assert res.status_code == 400
    assert res.json()["error"]["code"] == -32001
