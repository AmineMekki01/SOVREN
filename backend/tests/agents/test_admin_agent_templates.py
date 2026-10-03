"""Tests for admin agent templates API."""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.main import app as fastapi_app
from app.models import AgentSettings, Skill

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


async def test_deploy_template_creates_bundled_agent_skills(client, admin_headers, session_factory, monkeypatch):
    """Skills shipped inside a template become agent-scoped Skill rows at
    deploy time so the new agent can read them via read_skill immediately."""
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Test Template",
        "agent_config": {"slug": "test", "name": "Test", "tools": []},
        "workflows": [],
        "skills": [
            {"name": "data-quality-audit", "description": "Integrity checks.", "content": "# Audit\nDo checks."},
            {"name": "chart-design", "description": "Chart picking.", "content": "# Charts"},
        ],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "skilled-agent"},
    )
    assert res.status_code == 201

    async with session_factory() as session:
        rows = (await session.execute(
            select(Skill).where(Skill.agent_slug == "skilled-agent").order_by(Skill.name)
        )).scalars().all()

    assert [r.name for r in rows] == ["chart-design", "data-quality-audit"]
    assert all(r.scope == "agent" and r.is_enabled for r in rows)
    assert rows[1].content.startswith("# Audit")


async def test_deploy_template_defaults_llm_model_when_template_omits_it(client, admin_headers, monkeypatch):
    """Templates like deep_research.json/legal.json don't set llm_model --
    the deployed agent must still get a real, profile-appropriate model, not
    be left unset."""
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Test Template",
        "agent_config": {"slug": "test", "name": "Test", "tools": []},
        "workflows": [],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "deployed-no-model"},
    )
    assert res.status_code == 201
    from app.domains.agents.runtime.catalogue import cheapest_model_id
    assert res.json()["llm_model"] == cheapest_model_id("eu_sovereign")


async def test_deploy_deep_research_template_fills_in_per_step_model_defaults(client, admin_headers, monkeypatch):
    """deep_research.json's research_config sets iteration limits and search
    tools but never the four per-step models -- left unset, they fall back
    to DeepResearchConfig's own default (the global EU-sovereign
    DEFAULT_MODEL) regardless of the tenant's sovereignty profile, and the
    admin's per-step model dropdowns show no selected value at all."""
    monkeypatch.setattr("app.domains.agents.routers.templates.load_template", lambda tid: {
        "id": tid,
        "name": "Deep Research Agent",
        "agent_config": {
            "slug": "test", "name": "Test", "agent_type": "deep_research", "tools": ["web_search"],
            "research_config": {
                "max_researcher_iterations": 5, "max_concurrent_research_units": 3,
                "max_react_tool_calls": 8, "search_tools": ["web_search"], "connected_sources": [],
            },
        },
        "workflows": [],
    })
    res = await client.post(
        "/api/admin/agent-templates/test/deploy",
        headers=admin_headers,
        json={"slug": "deployed-dr"},
    )
    assert res.status_code == 201
    body = res.json()
    from app.domains.agents.runtime.catalogue import cheapest_model_id
    cheapest = cheapest_model_id("eu_sovereign")
    for field in ("clarification_model", "research_model", "compression_model", "final_report_model"):
        assert body["research_config"][field] == cheapest, field
    # non-model fields from the template are untouched
    assert body["research_config"]["max_researcher_iterations"] == 5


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
    # singleton type -> the submitted slug is ignored in favor of the fixed canonical one
    assert body["slug"] == "data_analyst"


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
    assert body["slug"] == "legal_contract"
    from app.domains.agents.runtime.catalogue import cheapest_model_id
    assert body["legal_config"] == {
        "guidelines_text": "", "guidelines_filename": "", "template_text": "", "template_filename": "",
        "review_model": cheapest_model_id("eu_sovereign"),
    }


async def test_deploy_deep_research_template_uses_the_canonical_slug(client, admin_headers, mock_runtime):
    res = await client.post(
        "/api/admin/agent-templates/deep_research/deploy",
        headers=admin_headers,
        json={"slug": "deep-research-whatever"},
    )
    assert res.status_code == 201
    assert res.json()["slug"] == "deep_research"


async def test_deploy_singleton_template_twice_is_rejected(client, admin_headers, mock_runtime):
    first = await client.post(
        "/api/admin/agent-templates/deep_research/deploy",
        headers=admin_headers,
        json={"slug": "first-attempt"},
    )
    assert first.status_code == 201

    second = await client.post(
        "/api/admin/agent-templates/deep_research/deploy",
        headers=admin_headers,
        json={"slug": "second-attempt"},
    )
    assert second.status_code == 409
    assert "deep_research" in second.json()["detail"]
