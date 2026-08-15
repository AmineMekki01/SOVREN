"""Tests for admin agent templates API."""

from unittest.mock import AsyncMock

import pytest

from app.main import app as fastapi_app
from app.models import AgentSettings

pytestmark = pytest.mark.asyncio


@pytest.fixture
def mock_runtime():
    """Attach a mock runtime to app.state so refresh_graph calls are observable,
    mirroring how the real AgentRuntime lives on app.state in production."""
    runtime = AsyncMock()
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_list_templates_admin_only(client, auth_headers):
    res = await client.get("/api/admin/agent-templates", headers=auth_headers)
    assert res.status_code == 403


async def test_list_templates(client, admin_headers):
    res = await client.get("/api/admin/agent-templates", headers=admin_headers)
    assert res.status_code == 200
    templates = res.json()
    assert isinstance(templates, list)
    assert len(templates) > 0
    ids = [t["id"] for t in templates]
    assert "hr_specialist" in ids


async def test_get_template_detail(client, admin_headers):
    res = await client.get("/api/admin/agent-templates/hr_specialist", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == "hr_specialist"
    assert "agent_config" in data


async def test_get_nonexistent_template(client, admin_headers):
    res = await client.get("/api/admin/agent-templates/nonexistent", headers=admin_headers)
    assert res.status_code == 404


async def test_deploy_template(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Test Template",
        "agent_config": {"slug": "test", "name": "Test", "tools": ["retrieve"]},
        "workflows": [],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "deployed-test"},
    )
    assert res.status_code == 201
    assert res.json()["slug"] == "deployed-test"


async def test_deploy_template_refreshes_runtime(client, admin_headers, monkeypatch, mock_runtime):
    """Regression test: a newly deployed agent must be usable immediately, not
    only after a process restart - the runtime's in-memory registry is a cached
    snapshot that only updates when something explicitly calls refresh_graph()."""
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Test Template",
        "agent_config": {"slug": "test", "name": "Test", "tools": []},
        "workflows": [],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "refresh-check"},
    )
    assert res.status_code == 201
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_deploy_duplicate_slug(client, admin_headers, session_factory):
    async with session_factory() as session:
        session.add(AgentSettings(slug="dup-deploy", name="Existing"))
        await session.commit()
    res = await client.post(
        "/api/admin/agent-templates/hr_specialist/deploy",
        headers=admin_headers,
        json={"slug": "dup-deploy"},
    )
    assert res.status_code == 409


async def test_deploy_template_with_custom_name(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Original",
        "agent_config": {"slug": "test", "name": "Original", "tools": []},
        "workflows": [],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "custom-name", "name": "Custom Name"},
    )
    assert res.status_code == 201
    assert res.json()["name"] == "Custom Name"


async def test_deploy_data_analyst_template(client, admin_headers, mock_runtime):
    res = await client.post(
        "/api/admin/agent-templates/data_analyst/deploy",
        headers=admin_headers,
        json={"slug": "data-analyst-1"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["agent_type"] == "data_analysis"
    assert "execute_code" in body["tools"]
    assert body["allow_uploads"] is True


async def test_deploy_legal_template(client, admin_headers, mock_runtime):
    res = await client.post(
        "/api/admin/agent-templates/legal/deploy",
        headers=admin_headers,
        json={"slug": "legal-1"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["agent_type"] == "legal"
    assert body["allow_uploads"] is True
    assert body["legal_config"] == {
        "guidelines_text": "", "guidelines_filename": "", "template_text": "", "template_filename": "",
    }
