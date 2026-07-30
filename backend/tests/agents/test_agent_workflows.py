import pytest


WORKFLOW_BODY = {
    "name": "Research then summarize",
    "description": "test workflow",
    "enabled": False,
    "definition": {
        "input_schema": ["query"],
        "nodes": [
            {"id": "step_1", "agent_slug": "helper", "output_var": "result",
             "inputs": [{"name": "query", "source": "input.query"}],
             "outputs": [{"name": "result"}]},
        ],
        "edges": [],
        "output": "{{step_1.result}}",
    },
}


@pytest.fixture
async def helper_agent(session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="helper", name="Helper", agent_type="standard"))
        await session.commit()
    return "helper"


@pytest.fixture
async def owner_agent(session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="owner-agent", name="Owner", agent_type="standard"))
        await session.commit()
    return "owner-agent"


@pytest.mark.asyncio
async def test_get_workflow_returns_null_when_none_exists(client, admin_headers, owner_agent, helper_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() is None


@pytest.mark.asyncio
async def test_upsert_creates_then_updates(client, admin_headers, owner_agent, helper_agent):
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=WORKFLOW_BODY)
    assert r.status_code == 200
    assert r.json()["name"] == "Research then summarize"

    updated_body = {**WORKFLOW_BODY, "name": "Renamed"}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=updated_body)
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"

    r = await client.get(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers)
    assert r.json()["name"] == "Renamed"


@pytest.mark.asyncio
async def test_delete_workflow(client, admin_headers, owner_agent, helper_agent):
    await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=WORKFLOW_BODY)
    r = await client.delete(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers)
    assert r.status_code == 204

    r = await client.get(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers)
    assert r.json() is None


@pytest.mark.asyncio
async def test_delete_nonexistent_workflow_is_404(client, admin_headers, owner_agent):
    r = await client.delete(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_rejects_edge_to_unknown_node(client, admin_headers, owner_agent, helper_agent):
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "edges": [{"id": "e1", "source": "step_1", "target": "ghost"}]}}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=body)
    assert r.status_code == 422
    assert "ghost" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_unknown_agent_slug(client, admin_headers, owner_agent):
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": [{"id": "step_1", "agent_slug": "does-not-exist", "output_var": "result"}]}}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=body)
    assert r.status_code == 422
    assert "does-not-exist" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_a_cycle(client, admin_headers, owner_agent, helper_agent):
    nodes = [
        {"id": "a", "agent_slug": "helper", "output_var": "out"},
        {"id": "b", "agent_slug": "helper", "output_var": "out"},
    ]
    edges = [{"id": "e1", "source": "a", "target": "b"}, {"id": "e2", "source": "b", "target": "a"}]
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": nodes, "edges": edges}}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=body)
    assert r.status_code == 422
    assert "cycle" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_over_node_cap(client, admin_headers, owner_agent, helper_agent):
    from app.domains.agents.workflow_validation import MAX_WORKFLOW_NODES

    nodes = [{"id": f"n{i}", "agent_slug": "helper", "output_var": "out"} for i in range(MAX_WORKFLOW_NODES + 1)]
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": nodes, "edges": []}}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=body)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_rejects_enabling_on_non_standard_agent_type(client, admin_headers, session_factory, helper_agent):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="dr-agent", name="DR", agent_type="deep_research"))
        await session.commit()

    body = {**WORKFLOW_BODY, "enabled": True}
    r = await client.put("/api/admin/agents/dr-agent/workflow", headers=admin_headers, json=body)
    assert r.status_code == 422
    assert "standard" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_agent_type_change_while_workflow_enabled(client, admin_headers, owner_agent, helper_agent):
    body = {**WORKFLOW_BODY, "enabled": True}
    r = await client.put(f"/api/admin/agents/{owner_agent}/workflow", headers=admin_headers, json=body)
    assert r.status_code == 200

    r = await client.put(f"/api/admin/agents/{owner_agent}", headers=admin_headers, json={"agent_type": "deep_research"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_unauthenticated_is_rejected(client, owner_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflow")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_workflow_is_tenant_isolated(client, admin_headers, owner_agent, helper_agent, session_factory):
    """A workflow belonging to another tenant must be neither visible nor
    editable -- defense-in-depth on top of RLS."""
    import uuid

    from app.models import AgentSettings, Tenant

    other_tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=other_tenant_id, slug="other-wf-tenant", name="Other"))
        session.add(AgentSettings(tenant_id=other_tenant_id, slug="other-owner", name="Other Owner", agent_type="standard"))
        await session.commit()

    r = await client.get("/api/admin/agents/other-owner/workflow", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() is None
