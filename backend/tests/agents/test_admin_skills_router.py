"""Tests for the admin skills API (app/domains/agents/routers/skills.py)."""

from unittest.mock import AsyncMock

import pytest

from app.main import app as fastapi_app
from app.models import AgentSettings, AgentSkill, Skill

pytestmark = pytest.mark.asyncio


@pytest.fixture
def mock_runtime():
    """Attach a mock runtime to app.state so refresh_graph calls are observable."""
    runtime = AsyncMock()
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def _seed_agent(session_factory, slug="hr", **kwargs):
    async with session_factory() as session:
        agent = AgentSettings(slug=slug, name=kwargs.pop("name", "HR Agent"), **kwargs)
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        return agent


async def _seed_skill(session_factory, **kwargs):
    async with session_factory() as session:
        skill = Skill(
            name=kwargs.pop("name", "Doc lookup"),
            description=kwargs.pop("description", "Looks up docs"),
            content=kwargs.pop("content", "some content"),
            scope=kwargs.pop("scope", "shared"),
            agent_slug=kwargs.pop("agent_slug", None),
            is_enabled=kwargs.pop("is_enabled", True),
            created_by=kwargs.pop("created_by", "admin@example.com"),
            **kwargs,
        )
        session.add(skill)
        await session.commit()
        await session.refresh(skill)
        return skill


async def _assign_skill(session_factory, agent_slug, skill_id):
    async with session_factory() as session:
        session.add(AgentSkill(agent_slug=agent_slug, skill_id=skill_id))
        await session.commit()


# ---------------------------------------------------------------------------
# list/create/update/delete shared skills (/admin/skills)
# ---------------------------------------------------------------------------


async def test_list_all_skills_admin_only(client, auth_headers):
    res = await client.get("/api/admin/skills", headers=auth_headers)
    assert res.status_code == 403


async def test_list_all_skills(client, admin_headers, session_factory):
    await _seed_skill(session_factory, name="Skill A")
    await _seed_skill(session_factory, name="Skill B")
    res = await client.get("/api/admin/skills", headers=admin_headers)
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Skill A", "Skill B"}


async def test_create_skill(client, admin_headers, mock_runtime):
    res = await client.post(
        "/api/admin/skills",
        headers=admin_headers,
        json={"name": "New Skill", "description": "desc", "content": "body"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "New Skill"
    assert body["scope"] == "shared"
    assert body["created_by"] == "admin@example.com"
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_update_skill_not_found(client, admin_headers):
    res = await client.put(
        "/api/admin/skills/00000000-0000-0000-0000-000000000000",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert res.status_code == 404


async def test_update_skill(client, admin_headers, session_factory, mock_runtime):
    skill = await _seed_skill(session_factory)
    res = await client.put(
        f"/api/admin/skills/{skill.id}",
        headers=admin_headers,
        json={"name": "Renamed", "is_enabled": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "Renamed"
    assert body["is_enabled"] is False
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_delete_skill_not_found(client, admin_headers):
    res = await client.delete("/api/admin/skills/00000000-0000-0000-0000-000000000000", headers=admin_headers)
    assert res.status_code == 404


async def test_delete_skill(client, admin_headers, session_factory, mock_runtime):
    skill = await _seed_skill(session_factory)
    res = await client.delete(f"/api/admin/skills/{skill.id}", headers=admin_headers)
    assert res.status_code == 204
    mock_runtime.refresh_graph.assert_awaited_once()

    list_res = await client.get("/api/admin/skills", headers=admin_headers)
    assert list_res.json() == []


# ---------------------------------------------------------------------------
# list/create/update/delete agent-scoped skills (/admin/agents/{slug}/skills)
# ---------------------------------------------------------------------------


async def test_list_agent_skills_combines_own_and_assigned_shared(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    await _seed_skill(session_factory, name="Own Skill", scope="agent", agent_slug="hr")
    shared = await _seed_skill(session_factory, name="Shared Skill", scope="shared")
    await _assign_skill(session_factory, "hr", shared.id)

    res = await client.get("/api/admin/agents/hr/skills", headers=admin_headers)
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Own Skill", "Shared Skill"}


async def test_list_agent_skills_uses_draft_config_when_published(client, admin_headers, session_factory):
    shared = await _seed_skill(session_factory, name="Draft Shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": [str(shared.id)]})

    res = await client.get("/api/admin/agents/hr/skills", headers=admin_headers)
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Draft Shared"}


async def test_create_agent_skill(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr")
    res = await client.post(
        "/api/admin/agents/hr/skills",
        headers=admin_headers,
        json={"name": "Agent Skill", "description": "desc"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["scope"] == "agent"
    assert body["agent_slug"] == "hr"
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_create_agent_skill_on_published_agent_stages_as_draft(client, admin_headers, session_factory, mock_runtime):
    """Adding a skill to an already-published agent must not go live
    immediately -- it should stage in draft_config, same as every other
    field edit, so the agent shows unpublished changes until published."""
    await _seed_agent(session_factory, slug="hr", is_published=True)

    res = await client.post(
        "/api/admin/agents/hr/skills",
        headers=admin_headers,
        json={"name": "Agent Skill", "description": "desc"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["scope"] == "agent"
    mock_runtime.refresh_graph.assert_not_awaited()

    async with session_factory() as session:
        from sqlalchemy import select
        no_real_row = await session.scalar(select(Skill).where(Skill.name == "Agent Skill"))
        assert no_real_row is None

        agent = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "hr"))
        assert agent.draft_config is not None
        assert body["id"] in agent.draft_config["skill_creates"]
        assert agent.draft_config["skill_creates"][body["id"]]["name"] == "Agent Skill"


async def test_update_agent_skill_wrong_slug_not_found(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="sales")
    res = await client.put(
        f"/api/admin/agents/hr/skills/{skill.id}",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert res.status_code == 404


async def test_update_agent_skill(client, admin_headers, session_factory, mock_runtime):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr")
    res = await client.put(
        f"/api/admin/agents/hr/skills/{skill.id}",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Renamed"
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_update_agent_skill_on_published_agent_stages_edit_not_live(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr", is_published=True)
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr", name="Old Name")

    res = await client.put(
        f"/api/admin/agents/hr/skills/{skill.id}",
        headers=admin_headers,
        json={"name": "Renamed"},
    )
    assert res.status_code == 200
    assert res.json()["name"] == "Renamed"
    mock_runtime.refresh_graph.assert_not_awaited()

    async with session_factory() as session:
        from sqlalchemy import select
        live = await session.get(Skill, skill.id)
        assert live.name == "Old Name"

        agent = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "hr"))
        assert agent.draft_config["skill_edits"][str(skill.id)]["name"] == "Renamed"


async def test_delete_agent_skill_wrong_slug_not_found(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="sales")
    res = await client.delete(f"/api/admin/agents/hr/skills/{skill.id}", headers=admin_headers)
    assert res.status_code == 404


async def test_delete_agent_skill(client, admin_headers, session_factory, mock_runtime):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr")
    res = await client.delete(f"/api/admin/agents/hr/skills/{skill.id}", headers=admin_headers)
    assert res.status_code == 204
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_delete_agent_skill_on_published_agent_stages_delete_not_live(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr", is_published=True)
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr")

    res = await client.delete(f"/api/admin/agents/hr/skills/{skill.id}", headers=admin_headers)
    assert res.status_code == 204
    mock_runtime.refresh_graph.assert_not_awaited()

    async with session_factory() as session:
        from sqlalchemy import select
        still_there = await session.get(Skill, skill.id)
        assert still_there is not None

        agent = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "hr"))
        assert str(skill.id) in agent.draft_config["skill_deletes"]


async def test_list_agent_skills_merges_pending_creates_edits_and_deletes(client, admin_headers, session_factory):
    kept = await _seed_skill(session_factory, scope="agent", agent_slug="hr", name="Kept")
    edited = await _seed_skill(session_factory, scope="agent", agent_slug="hr", name="Old Name")
    deleted = await _seed_skill(session_factory, scope="agent", agent_slug="hr", name="Doomed")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={
        "skill_creates": {"11111111-1111-1111-1111-111111111111": {"name": "Pending", "description": "d"}},
        "skill_edits": {str(edited.id): {"name": "New Name"}},
        "skill_deletes": [str(deleted.id)],
    })

    res = await client.get("/api/admin/agents/hr/skills", headers=admin_headers)
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Kept", "New Name", "Pending"}


# ---------------------------------------------------------------------------
# toggle
# ---------------------------------------------------------------------------


async def test_toggle_agent_skill_not_found(client, admin_headers):
    res = await client.post(
        "/api/admin/agents/hr/skills/00000000-0000-0000-0000-000000000000/toggle", headers=admin_headers
    )
    assert res.status_code == 404


async def test_toggle_agent_skill_own_scope(client, admin_headers, session_factory, mock_runtime):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr", is_enabled=True)
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["is_enabled"] is False
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_toggle_agent_skill_own_scope_wrong_agent_not_found(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="sales")
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 404


async def test_toggle_shared_skill_agent_not_found(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 404


async def test_toggle_shared_skill_not_assigned_unpublished(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="shared")
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 404


async def test_toggle_shared_skill_assigned_unpublished(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="shared", is_enabled=True)
    await _assign_skill(session_factory, "hr", skill.id)

    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["is_enabled"] is False
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_toggle_shared_skill_not_in_draft_config_not_found(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": []})
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 404


async def test_toggle_shared_skill_in_draft_config(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared", is_enabled=True)
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": [str(skill.id)]})
    res = await client.post(f"/api/admin/agents/hr/skills/{skill.id}/toggle", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["is_enabled"] is False


# ---------------------------------------------------------------------------
# assign / unassign shared skills
# ---------------------------------------------------------------------------


async def test_assign_shared_skill_not_found(client, admin_headers):
    res = await client.post(
        "/api/admin/agents/hr/skills/assign",
        headers=admin_headers,
        json={"skill_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert res.status_code == 404


async def test_assign_shared_skill_not_shared_type(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="agent", agent_slug="hr")
    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 400


async def test_assign_shared_skill_agent_not_found(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 404


async def test_assign_shared_skill_unpublished(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="shared")
    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 200
    mock_runtime.refresh_graph.assert_awaited_once()

    list_res = await client.get("/api/admin/agents/hr/skills", headers=admin_headers)
    assert {s["name"] for s in list_res.json()} == {skill.name}


async def test_assign_shared_skill_already_assigned_unpublished_conflict(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="shared")
    await _assign_skill(session_factory, "hr", skill.id)
    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 409


async def test_assign_shared_skill_published_draft(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": []})

    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 200


async def test_assign_shared_skill_published_already_in_draft_conflict(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": [str(skill.id)]})

    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 409


async def test_assign_shared_skill_published_no_draft_uses_published_ids(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True)
    await _assign_skill(session_factory, "hr", skill.id)

    res = await client.post(
        "/api/admin/agents/hr/skills/assign", headers=admin_headers, json={"skill_id": str(skill.id)}
    )
    assert res.status_code == 409


async def test_unassign_shared_skill_agent_not_found(client, admin_headers):
    res = await client.delete(
        "/api/admin/agents/hr/skills/00000000-0000-0000-0000-000000000000/unassign", headers=admin_headers
    )
    assert res.status_code == 404


async def test_unassign_shared_skill_unpublished_not_assigned(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    res = await client.delete(
        "/api/admin/agents/hr/skills/00000000-0000-0000-0000-000000000000/unassign", headers=admin_headers
    )
    assert res.status_code == 404


async def test_unassign_shared_skill_unpublished(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr")
    skill = await _seed_skill(session_factory, scope="shared")
    await _assign_skill(session_factory, "hr", skill.id)

    res = await client.delete(f"/api/admin/agents/hr/skills/{skill.id}/unassign", headers=admin_headers)
    assert res.status_code == 204
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_unassign_shared_skill_published_draft_not_assigned(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": []})
    res = await client.delete(
        "/api/admin/agents/hr/skills/00000000-0000-0000-0000-000000000000/unassign", headers=admin_headers
    )
    assert res.status_code == 404


async def test_unassign_shared_skill_published_draft(client, admin_headers, session_factory):
    skill = await _seed_skill(session_factory, scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": [str(skill.id)]})

    res = await client.delete(f"/api/admin/agents/hr/skills/{skill.id}/unassign", headers=admin_headers)
    assert res.status_code == 204

    list_res = await client.get("/api/admin/agents/hr/skills", headers=admin_headers)
    assert list_res.json() == []


# ---------------------------------------------------------------------------
# batch update
# ---------------------------------------------------------------------------


async def test_batch_update_agent_skills_agent_not_found(client, admin_headers):
    res = await client.post(
        "/api/admin/agents/hr/skills/batch", headers=admin_headers, json={"assign": [], "unassign": []}
    )
    assert res.status_code == 404


async def test_batch_update_agent_skills_unpublished(client, admin_headers, session_factory, mock_runtime):
    await _seed_agent(session_factory, slug="hr")
    keep = await _seed_skill(session_factory, name="Keep", scope="shared")
    drop = await _seed_skill(session_factory, name="Drop", scope="shared")
    await _assign_skill(session_factory, "hr", drop.id)

    res = await client.post(
        "/api/admin/agents/hr/skills/batch",
        headers=admin_headers,
        json={"assign": [str(keep.id)], "unassign": [str(drop.id)]},
    )
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Keep"}
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_batch_update_agent_skills_published_draft(client, admin_headers, session_factory):
    keep = await _seed_skill(session_factory, name="Keep", scope="shared")
    drop = await _seed_skill(session_factory, name="Drop", scope="shared")
    await _seed_agent(session_factory, slug="hr", is_published=True, draft_config={"skill_ids": [str(drop.id)]})

    res = await client.post(
        "/api/admin/agents/hr/skills/batch",
        headers=admin_headers,
        json={"assign": [str(keep.id)], "unassign": [str(drop.id)]},
    )
    assert res.status_code == 200
    names = {s["name"] for s in res.json()}
    assert names == {"Keep"}
