"""Tests for admin agent settings API."""

from unittest.mock import AsyncMock

import pytest

from app.main import app as fastapi_app
from app.models import AgentSettings, AgentVersion, Connector, Secret, UploadSettings

pytestmark = pytest.mark.asyncio


async def test_verification_policy_is_staged_published_and_restored(
    client, admin_headers, session_factory, mock_runtime,
):
    import uuid
    from app.domains.evals.services.runner import snapshot_agent_config

    await _seed_agent(session_factory, slug="policy-agent", memory_enabled=True, allow_uploads=False, is_published=True)
    saved = await client.post("/api/admin/agents/policy-agent/draft", headers=admin_headers,
                              json={"memory_verification_policy": "skip_quick"})
    assert saved.status_code == 200
    assert saved.json()["memory_verification_policy"] == "always"
    assert saved.json()["draft_config"]["memory_verification_policy"] == "skip_quick"
    published = await client.post("/api/admin/agents/policy-agent/publish", headers=admin_headers, json={})
    assert published.status_code == 200
    assert published.json()["memory_verification_policy"] == "skip_quick"
    assert published.json()["draft_config"] is None
    async with session_factory() as session:
        agent = await session.get(AgentSettings, uuid.UUID(published.json()["id"]))
        assert (await snapshot_agent_config(session, agent))["memory_verification_policy"] == "skip_quick"
    restored = await client.post(
        f"/api/admin/agents/policy-agent/restore/{published.json()['published_version_id']}",
        headers=admin_headers)
    assert restored.status_code == 200
    assert restored.json()["memory_verification_policy"] == "always"


async def test_restore_old_version_restores_default_memory_verification(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory, slug="old-policy", memory_verification_policy="skip_quick", allow_uploads=False)
    async with session_factory() as session:
        version = AgentVersion(agent_settings_id=agent.id, version_number=1, config={"allow_uploads": False})
        session.add(version)
        await session.commit()
        version_id = version.id
    restored = await client.post(f"/api/admin/agents/old-policy/restore/{version_id}", headers=admin_headers)
    assert restored.status_code == 200
    assert restored.json()["memory_verification_policy"] == "always"


@pytest.fixture
def mock_runtime():
    """Attach a mock runtime to app.state so refresh_graph calls are observable,
    mirroring how the real AgentRuntime lives on app.state in production."""
    runtime = AsyncMock()
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def _seed_agent(session_factory, slug="hr", **kwargs):
    async with session_factory() as session:
        agent = AgentSettings(slug=slug, name=kwargs.get("name", "HR Agent"), **{k: v for k, v in kwargs.items() if k != "name"})
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        return agent


async def _seed_upload_settings(session_factory, monkeypatch=None):
    from cryptography.fernet import Fernet
    from app.core.config import settings
    if monkeypatch:
        monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    async with session_factory() as session:
        secret = Secret(slug="s3-uploads-secret", name="S3 Secret", secret_type="s3", credentials_encrypted="enc")
        session.add(secret)
        await session.flush()
        conn = Connector(slug="s3-uploads", name="S3", connector_type="s3", secret_id=secret.id)
        session.add(conn)
        await session.commit()
        await session.refresh(conn)
        us = UploadSettings(enabled=True, s3_connector_id=conn.id, s3_bucket="test")
        session.add(us)
        await session.commit()


async def test_list_models_admin_only(client, auth_headers):
    res = await client.get("/api/admin/agents/models", headers=auth_headers)
    assert res.status_code == 403


async def test_list_models(client, admin_headers):
    from app.core.config import settings

    if not settings.scw_secret_key:
        return  # glm-5.2 only shows up when the tenant can actually use it

    res = await client.get("/api/admin/agents/models", headers=admin_headers)
    assert res.status_code == 200
    models = res.json()
    assert isinstance(models, list)
    assert all("name" in m and "provider" in m and "label" in m for m in models)
    names = [m["name"] for m in models]

    assert "glm-5.2" in names
    assert "gpt-5.6-sol" not in names


async def test_list_models_includes_the_cost_guide(client, admin_headers):
    """Each model option carries what an admin needs to choose one: context
    window, max output tokens, and estimated credits per mode -- with and
    without a web search call -- so the choice can be made on this page."""
    from app.core.config import settings

    if not settings.scw_secret_key:
        return  # glm-5.2 only shows up when the tenant can actually use it

    res = await client.get("/api/admin/agents/models", headers=admin_headers)
    models = res.json()
    glm = next(m for m in models if m["name"] == "glm-5.2")

    assert glm["context_window"] > 0
    assert glm["max_output_tokens"] > 0

    estimate = glm["cost_estimate"]
    assert estimate["quick"] > 0
    assert estimate["quick_with_search"] > estimate["quick"]
    # glm-5.2 doesn't support_reasoning_effort -- mode alone shouldn't
    # change cost, only deep's extra reflection call should. The exact 2x
    # relationship is asserted at the unit level (unrounded USD) in
    # test_pricing.py; whole-credit rounding can collapse it here.
    assert estimate["quick"] == estimate["mid"]
    assert estimate["deep"] >= estimate["quick"]


async def test_list_models_max_output_is_not_just_the_context_window(client, admin_headers):
    """Regression: max_output_tokens must be the model's real published cap,
    not silently fall back to context_window for every model -- a reasoning
    model's output cap is well below its context window."""
    from app.core.config import settings

    if not settings.openai_api_key:
        return  # gpt-5.6-* only shows up when the tenant can actually use it

    res = await client.get("/api/admin/agents/models?all=true", headers=admin_headers)
    sol = next(m for m in res.json() if m["name"] == "gpt-5.6-sol")
    assert sol["max_output_tokens"] < sol["context_window"]


async def test_list_models_all_includes_both_profiles_with_a_selectable_flag(client, admin_headers):
    """The model guide (all=true) shows every model regardless of the
    tenant's current sovereignty profile, so an admin can compare before
    deciding whether to change it -- but flags which ones they can actually
    pick today, since that's still fenced."""
    from app.core.config import settings

    if not settings.openai_api_key:
        return  # frontier entries are dropped by is_available without a key

    default_res = await client.get("/api/admin/agents/models", headers=admin_headers)
    default_names = {m["name"] for m in default_res.json()}
    assert "gpt-5.6-sol" not in default_names  # default tenant profile is eu_sovereign

    res = await client.get("/api/admin/agents/models?all=true", headers=admin_headers)
    models = res.json()
    names = {m["name"] for m in models}
    assert "gpt-5.6-sol" in names
    assert "glm-5.2" in names

    sol = next(m for m in models if m["name"] == "gpt-5.6-sol")
    glm = next(m for m in models if m["name"] == "glm-5.2")
    assert sol["selectable"] is False
    assert glm["selectable"] is True


async def test_parse_legal_config_upload_admin_only(client, auth_headers):
    res = await client.post(
        "/api/admin/agents/legal-config/parse-upload",
        headers=auth_headers,
        files={"file": ("guidelines.txt", b"No unlimited liability.", "text/plain")},
    )
    assert res.status_code == 403


async def test_parse_legal_config_upload_extracts_text(client, admin_headers):
    res = await client.post(
        "/api/admin/agents/legal-config/parse-upload",
        headers=admin_headers,
        files={"file": ("guidelines.txt", b"No unlimited liability.", "text/plain")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["text"] == "No unlimited liability."
    assert body["filename"] == "guidelines.txt"


async def test_parse_legal_config_upload_rejects_oversized_file(client, admin_headers, monkeypatch):
    monkeypatch.setattr(
        "app.domains.agents.routers.admin.MAX_LEGAL_CONFIG_UPLOAD_BYTES", 10
    )
    res = await client.post(
        "/api/admin/agents/legal-config/parse-upload",
        headers=admin_headers,
        files={"file": ("guidelines.txt", b"this is more than ten bytes", "text/plain")},
    )
    assert res.status_code == 413


async def test_parse_legal_config_upload_routes_through_shared_parser(client, admin_headers, monkeypatch):
    """PDF/DOCX extraction is the same parse_upload used for chat attachments --
    verify the endpoint dispatches to it rather than reimplementing extraction."""
    from unittest.mock import AsyncMock

    mock_parse = AsyncMock(return_value="extracted contract guideline text")
    monkeypatch.setattr("app.domains.agents.routers.admin.parse_upload", mock_parse)

    res = await client.post(
        "/api/admin/agents/legal-config/parse-upload",
        headers=admin_headers,
        files={"file": ("guidelines.pdf", b"%PDF-fake-bytes", "application/pdf")},
    )
    assert res.status_code == 200
    assert res.json()["text"] == "extracted contract guideline text"
    mock_parse.assert_awaited_once()
    assert mock_parse.await_args.args[1:] == ("application/pdf", "guidelines.pdf")


async def test_list_agent_settings(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.get("/api/admin/agents", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert any(a["slug"] == "hr" for a in data)


async def test_get_agent_setting(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.get("/api/admin/agents/hr", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["slug"] == "hr"


async def test_get_nonexistent_agent(client, admin_headers):
    res = await client.get("/api/admin/agents/nonexistent", headers=admin_headers)
    assert res.status_code == 404


async def test_create_agent_setting(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "new-agent", "name": "New Agent", "system_prompt": "You are new."},
    )
    assert res.status_code == 201
    assert res.json()["slug"] == "new-agent"


async def test_create_agent_defaults_llm_model_to_cheapest_in_profile(client, admin_headers, session_factory, monkeypatch):
    """A new agent must not be left with llm_model unset -- an unset model
    resolves to the platform's single global default at runtime, which is an
    EU-sovereign model regardless of the tenant's actual sovereignty profile."""
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "no-model-agent", "name": "No Model Agent"},
    )
    assert res.status_code == 201
    from app.domains.agents.runtime.catalogue import cheapest_model_id
    assert res.json()["llm_model"] == cheapest_model_id("eu_sovereign")


async def test_create_agent_fills_missing_research_config_model_fields(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "dr-agent", "name": "DR Agent", "agent_type": "deep_research",
            "research_config": {"max_researcher_iterations": 5, "search_tools": ["web_search"]},
        },
    )
    assert res.status_code == 201
    from app.domains.agents.runtime.catalogue import cheapest_model_id
    cheapest = cheapest_model_id("eu_sovereign")
    research_config = res.json()["research_config"]
    for field in ("clarification_model", "research_model", "compression_model", "final_report_model"):
        assert research_config[field] == cheapest, field
    assert research_config["max_researcher_iterations"] == 5


async def test_create_agent_rejects_out_of_range_research_config_numbers(client, admin_headers, session_factory, monkeypatch):
    """research_config previously had no server-side validation at all --
    an out-of-range value saved silently and fed straight into the research
    subgraph's loop counters. These must now be rejected at save time,
    matching how retrieval_top_k/web_search_max_results already behave."""
    await _seed_upload_settings(session_factory, monkeypatch)

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "dr-agent-bad", "name": "DR Agent Bad", "agent_type": "deep_research",
            "research_config": {"max_researcher_iterations": -1},
        },
    )
    assert res.status_code == 422

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "dr-agent-bad2", "name": "DR Agent Bad 2", "agent_type": "deep_research",
            "research_config": {"max_react_tool_calls": 9999},
        },
    )
    assert res.status_code == 422


async def test_update_agent_rejects_out_of_range_research_config_numbers(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="dr-existing", agent_type="deep_research")

    res = await client.put(
        "/api/admin/agents/dr-existing",
        headers=admin_headers,
        json={"research_config": {"max_concurrent_research_units": 0}},
    )
    assert res.status_code == 422

    res = await client.put(
        "/api/admin/agents/dr-existing",
        headers=admin_headers,
        json={"research_config": {"max_concurrent_research_units": 5}},
    )
    assert res.status_code == 200
    assert res.json()["research_config"]["max_concurrent_research_units"] == 5


async def test_create_agent_setting_with_suggested_prompts(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "new-agent", "name": "New Agent", "suggested_prompts": ["What can you help with?"]},
    )
    assert res.status_code == 201
    assert res.json()["suggested_prompts"] == ["What can you help with?"]


async def test_publish_agent_carries_suggested_prompts_into_version(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR", suggested_prompts=["Ask about PTO"])
    res = await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"notes": "Initial publish"},
    )
    assert res.status_code == 200
    versions_res = await client.get("/api/admin/agents/hr/versions/" + res.json()["published_version_id"], headers=admin_headers)
    assert versions_res.json()["config"]["suggested_prompts"] == ["Ask about PTO"]


async def test_create_duplicate_slug(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="dup")
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "dup", "name": "Duplicate"},
    )
    assert res.status_code == 409


async def test_create_agent_forces_the_canonical_slug_for_a_singleton_agent_type(
    client, admin_headers, session_factory, monkeypatch,
):
    """deep_research/legal/data_analysis agents get a fixed slug regardless
    of what's submitted -- there can only ever be one, so there's never a
    reason for its slug to vary (and varying it is exactly what let a
    deep-research agent's usage recording silently target the wrong slug)."""
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "whatever-the-admin-typed", "name": "Research", "agent_type": "deep_research"},
    )
    assert res.status_code == 201
    assert res.json()["slug"] == "deep_research"


async def test_create_agent_rejects_a_second_agent_of_a_singleton_type(
    client, admin_headers, session_factory, monkeypatch,
):
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="deep_research", agent_type="deep_research")

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "another-research-agent", "name": "Another Research", "agent_type": "deep_research"},
    )
    assert res.status_code == 409
    assert "deep_research" in res.json()["detail"]


async def test_create_agent_returns_a_clean_409_when_a_concurrent_create_wins_the_race(
    client, admin_headers, session_factory, monkeypatch,
):
    """Two requests deploying the same singleton agent at once can both pass
    the pre-check above before either commits. The slug's unique constraint
    is the real backstop -- this forces the commit to fail the way the
    second, losing request's would, and confirms it surfaces as the same
    friendly 409 rather than an uncaught IntegrityError (raw 500)."""
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.ext.asyncio import AsyncSession

    await _seed_upload_settings(session_factory, monkeypatch)

    async def _commit_loses_the_race(self, *args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("duplicate key value violates unique constraint"))

    monkeypatch.setattr(AsyncSession, "commit", _commit_loses_the_race)

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "whatever-the-admin-typed", "name": "Research", "agent_type": "deep_research"},
    )
    assert res.status_code == 409
    assert "deep_research" in res.json()["detail"]


async def test_update_agent_type_rejects_switching_to_a_singleton_type_already_taken(
    client, admin_headers, session_factory,
):
    await _seed_agent(session_factory, slug="deep_research", agent_type="deep_research")
    await _seed_agent(session_factory, slug="hr", name="HR", agent_type="standard")

    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"agent_type": "deep_research"},
    )
    assert res.status_code == 409


async def test_create_agent_restricted_visibility(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "restricted-agent",
            "name": "Restricted",
            "visibility": "restricted",
            "allowed_users": ["someone@example.com"],
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["visibility"] == "restricted"
    assert "admin@example.com" in data["allowed_users"]


async def test_update_agent_setting(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"system_prompt": "Updated prompt"},
    )
    assert res.status_code == 200
    assert res.json()["system_prompt"] == "Updated prompt"


async def test_update_agent_setting_rejects_too_many_suggested_prompts(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"suggested_prompts": [f"prompt {i}" for i in range(7)]},
    )
    assert res.status_code == 422


async def test_update_agent_setting_rejects_prompt_over_length_cap(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"suggested_prompts": ["x" * 301]},
    )
    assert res.status_code == 422


async def test_update_agent_setting_trims_and_drops_empty_prompts(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"suggested_prompts": ["  Ask about PTO  ", "", "   ", "Ask about payroll"]},
    )
    assert res.status_code == 200
    assert res.json()["suggested_prompts"] == ["Ask about PTO", "Ask about payroll"]


async def test_update_nonexistent_agent(client, admin_headers):
    res = await client.put(
        "/api/admin/agents/nonexistent",
        headers=admin_headers,
        json={"name": "Test"},
    )
    assert res.status_code == 404


async def test_update_unpublished_agent_refreshes_runtime(client, admin_headers, session_factory, mock_runtime):
    """Regression test: editing an unpublished agent writes straight to its live
    fields (there's no draft/live split until publish), so the runtime's cached
    graph must be refreshed or the change is silently invisible until restart."""
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"system_prompt": "Updated prompt"},
    )
    assert res.status_code == 200
    mock_runtime.refresh_graph.assert_awaited_once()


async def test_update_published_agent_does_not_refresh_runtime(client, admin_headers, session_factory, mock_runtime):
    """A published agent's edits go to draft_config only, with no live effect
    until publish (which already refreshes) - refreshing here would be
    unnecessary and misleading (the live graph didn't actually change)."""
    await _seed_agent(session_factory, slug="hr-published", name="HR", is_published=True)
    res = await client.put(
        "/api/admin/agents/hr-published",
        headers=admin_headers,
        json={"system_prompt": "Draft-only prompt"},
    )
    assert res.status_code == 200
    mock_runtime.refresh_graph.assert_not_awaited()


async def test_update_published_agent_with_unchanged_values_creates_no_draft(client, admin_headers, session_factory):
    """Saving without actually editing anything must not flip the agent to
    'Modified' - the PUT handler has to diff against the live values, not
    blindly merge whatever the client submitted into draft_config."""
    await _seed_agent(session_factory, slug="hr-published", name="HR", system_prompt="same", is_published=True)
    res = await client.put(
        "/api/admin/agents/hr-published",
        headers=admin_headers,
        json={"name": "HR", "system_prompt": "same"},
    )
    assert res.status_code == 200
    assert res.json()["draft_config"] is None


async def test_update_published_agent_reverting_field_clears_it_from_draft(client, admin_headers, session_factory):
    """Editing a field back to its published value should drop it from the
    draft, not leave a stale no-op override sitting in draft_config."""
    await _seed_agent(session_factory, slug="hr-published", name="HR", system_prompt="original", is_published=True)
    res = await client.put(
        "/api/admin/agents/hr-published",
        headers=admin_headers,
        json={"system_prompt": "changed"},
    )
    assert res.json()["draft_config"]["system_prompt"] == "changed"

    res = await client.put(
        "/api/admin/agents/hr-published",
        headers=admin_headers,
        json={"system_prompt": "original"},
    )
    assert res.status_code == 200
    assert res.json()["draft_config"] is None


async def test_delete_agent_setting(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="todelete")
    res = await client.delete("/api/admin/agents/todelete", headers=admin_headers)
    assert res.status_code == 204


async def test_delete_nonexistent_agent(client, admin_headers):
    res = await client.delete("/api/admin/agents/nonexistent", headers=admin_headers)
    assert res.status_code == 404


async def test_delete_agent_strips_it_from_other_agents_routes_to(client, admin_headers, session_factory):
    """The router already filters unknown slugs out of routes_to at request
    time, so a dangling reference was never a crash -- but it sat there
    forever as stale data with nothing to clean it up. Deleting the
    referenced agent should leave every other agent's routes_to consistent."""
    await _seed_agent(session_factory, slug="billing")
    await _seed_agent(session_factory, slug="orchestrator-a", is_orchestrator=True, routes_to=["billing", "hr"])
    await _seed_agent(session_factory, slug="orchestrator-b", is_orchestrator=True, routes_to=["billing"])
    await _seed_agent(session_factory, slug="unrelated", routes_to=None)

    res = await client.delete("/api/admin/agents/billing", headers=admin_headers)
    assert res.status_code == 204

    res_a = await client.get("/api/admin/agents/orchestrator-a", headers=admin_headers)
    assert res_a.json()["routes_to"] == ["hr"]

    res_b = await client.get("/api/admin/agents/orchestrator-b", headers=admin_headers)
    assert res_b.json()["routes_to"] == []

    res_unrelated = await client.get("/api/admin/agents/unrelated", headers=admin_headers)
    assert res_unrelated.json()["routes_to"] is None


async def test_delete_agent_blocked_by_enabled_workflow(client, admin_headers, session_factory):
    """Deleting an agent with an enabled workflow assigned to it must be
    blocked -- without this guard, the admin would silently lose access to
    an active workflow integration with no warning, unlike
    update_agent_setting's equivalent agent_type guard."""
    from sqlalchemy import select
    from app.models import AgentWorkflow

    await _seed_agent(session_factory, slug="hr", name="HR")
    async with session_factory() as session:
        wf = AgentWorkflow(slug="main", name="WF", enabled=True, definition={"nodes": [], "edges": []}, assigned_agent_slugs=["hr"])
        session.add(wf)
        await session.commit()

    res = await client.delete("/api/admin/agents/hr", headers=admin_headers)
    assert res.status_code == 422
    assert "workflow" in res.json()["detail"].lower()

    async with session_factory() as session:
        assert await session.scalar(select(AgentSettings).where(AgentSettings.slug == "hr")) is not None
        assert await session.scalar(select(AgentWorkflow).where(AgentWorkflow.slug == "main")) is not None


async def test_delete_agent_allowed_when_workflow_disabled(client, admin_headers, session_factory):
    from app.models import AgentWorkflow

    await _seed_agent(session_factory, slug="hr", name="HR")
    async with session_factory() as session:
        wf = AgentWorkflow(slug="main", name="WF", enabled=False, definition={"nodes": [], "edges": []}, assigned_agent_slugs=["hr"])
        session.add(wf)
        await session.commit()

    res = await client.delete("/api/admin/agents/hr", headers=admin_headers)
    assert res.status_code == 204


async def test_list_agent_versions(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory, slug="hr")
    async with session_factory() as session:
        v1 = AgentVersion(agent_settings_id=agent.id, version_number=1, config={"name": "v1"}, notes="initial")
        session.add(v1)
        await session.commit()
    res = await client.get("/api/admin/agents/hr/versions", headers=admin_headers)
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["version_number"] == 1


async def test_save_agent_draft(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="old")
    res = await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"system_prompt": "new draft prompt"},
    )
    assert res.status_code == 200
    assert res.json()["draft_config"] is not None
    assert res.json()["draft_config"]["system_prompt"] == "new draft prompt"


async def test_save_draft_filters_unchanged(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="same")
    res = await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"system_prompt": "same"},
    )
    assert res.status_code == 200
    assert res.json()["draft_config"] is None


async def test_publish_agent(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"notes": "Initial publish"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["is_published"] is True
    assert data["published_at"] is not None


async def test_first_publish_creates_version_one(client, admin_headers, session_factory, monkeypatch):
    """The very first publish of a brand-new agent must create version 1 --
    previously the snapshot was skipped whenever is_published/published_version_id
    were still unset, so a once-published agent showed "No versions yet" forever."""
    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    assert agent.is_published is False
    assert agent.published_version_id is None

    res = await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"notes": "Initial publish"},
    )
    assert res.status_code == 200
    published = res.json()
    assert published["published_version_id"] is not None

    versions_res = await client.get("/api/admin/agents/hr/versions", headers=admin_headers)
    assert versions_res.status_code == 200
    versions = versions_res.json()
    assert len(versions) == 1
    assert versions[0]["version_number"] == 1
    assert versions[0]["notes"] == "Initial publish"


async def test_publish_with_draft(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="live")
    await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"system_prompt": "draft prompt"},
    )
    res = await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"notes": "Publish with draft"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["is_published"] is True
    assert data["draft_config"] is None
    assert data["system_prompt"] == "draft prompt"


async def test_publish_agent_materializes_staged_skill_changes(client, admin_headers, session_factory, monkeypatch):
    """Per-agent skill create/update/delete on a published agent stages into
    draft_config (see skills.py) instead of touching real Skill rows -- this
    confirms publish_agent is what actually applies staged skill changes,
    same as it already does for shared-skill assignment (skill_ids)."""
    import uuid
    from sqlalchemy import select
    from app.models import Skill

    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR", is_published=True)

    async with session_factory() as session:
        to_edit = Skill(name="Old Name", description="old desc", content="old", scope="agent", agent_slug="hr", is_enabled=True, created_by="a@example.com")
        to_delete = Skill(name="Doomed", description="d", content="c", scope="agent", agent_slug="hr", is_enabled=True, created_by="a@example.com")
        session.add_all([to_edit, to_delete])
        await session.commit()
        await session.refresh(to_edit)
        await session.refresh(to_delete)
        edit_id, delete_id = str(to_edit.id), str(to_delete.id)

    create_res = await client.post(
        "/api/admin/agents/hr/skills", headers=admin_headers,
        json={"name": "New Skill", "description": "brand new"},
    )
    assert create_res.status_code == 201
    pending_create_id = create_res.json()["id"]

    await client.put(f"/api/admin/agents/hr/skills/{edit_id}", headers=admin_headers, json={"name": "Renamed"})
    await client.delete(f"/api/admin/agents/hr/skills/{delete_id}", headers=admin_headers)

    async with session_factory() as session:
        assert await session.get(Skill, uuid.UUID(pending_create_id)) is None
        live_edit = await session.get(Skill, uuid.UUID(edit_id))
        assert live_edit.name == "Old Name"
        assert await session.get(Skill, uuid.UUID(delete_id)) is not None

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={"notes": "publish skills"})
    assert res.status_code == 200
    assert res.json()["draft_config"] is None

    async with session_factory() as session:
        created = await session.scalar(select(Skill).where(Skill.name == "New Skill"))
        assert created is not None
        edited = await session.get(Skill, uuid.UUID(edit_id))
        assert edited.name == "Renamed"
        assert await session.get(Skill, uuid.UUID(delete_id)) is None


async def test_publish_agent_is_audited(client, admin_headers, session_factory, monkeypatch):
    """Publishing changes what a live agent actually says and does -- exactly
    the kind of action a security review asks "who did this and when"."""
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR")
    await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"notes": "Initial publish"},
    )

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "agent.publish")
        )
        assert entry is not None
        assert entry.target_id == "hr"


async def _seed_eval_run(session_factory, agent_id, config_source="published", passed=True, config_hash=None):
    """One completed eval run with a single result, for testing the
    eval-gated publish check."""
    from datetime import datetime, timezone

    from app.models import AgentEvalResult, AgentEvalRun, AgentEvalTest, AgentEvalTestSet

    async with session_factory() as session:
        test_set = AgentEvalTestSet(agent_id=agent_id, name="Regression", created_by="admin@sovren.fr")
        session.add(test_set)
        await session.flush()
        test = AgentEvalTest(test_set_id=test_set.id, question="What is our PTO policy?", expected_answer="25 days")
        session.add(test)
        await session.flush()

        run = AgentEvalRun(
            agent_id=agent_id, name="Nightly run", status="completed",
            config_source=config_source, created_by="admin@sovren.fr",
            completed_at=datetime.now(timezone.utc), config_hash=config_hash,
        )
        session.add(run)
        await session.flush()

        result = AgentEvalResult(
            run_id=run.id, test_id=test.id, actual_answer="25 days",
            score=1.0 if passed else 0.1, passed=passed,
            metric_passes={"answer_correctness": passed},
        )
        session.add(result)
        await session.commit()
        await session.refresh(run)
        return run


async def test_publish_succeeds_with_no_eval_history(client, admin_headers, session_factory, monkeypatch):
    """An agent that was never eval-instrumented must not be punished for it."""
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR")

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})
    assert res.status_code == 200


async def test_publish_succeeds_with_a_passing_eval(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    await _seed_eval_run(session_factory, agent.id, config_source="published", passed=True)

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})
    assert res.status_code == 200


async def test_publish_409s_on_failing_eval_without_override(client, admin_headers, session_factory, monkeypatch):
    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    run = await _seed_eval_run(session_factory, agent.id, config_source="published", passed=False)

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})

    assert res.status_code == 409
    body = res.json()
    assert body["code"] == "invalid_request"
    assert body["retryable"] is False
    assert body["context"]["run_id"] == str(run.id)
    assert body["context"]["failing_metrics"]


async def test_publish_succeeds_with_override_and_is_audited(client, admin_headers, session_factory, monkeypatch):
    from sqlalchemy import select

    from app.models.audit_log import AuditLog

    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    run = await _seed_eval_run(session_factory, agent.id, config_source="published", passed=False)

    res = await client.post(
        "/api/admin/agents/hr/publish",
        headers=admin_headers,
        json={"force_publish_despite_failing_eval": True},
    )

    assert res.status_code == 200
    assert res.json()["is_published"] is True

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "agent.publish", AuditLog.target_id == "hr")
        )
        assert entry.extra["published_despite_failing_eval"] is True
        assert entry.extra["eval_run_id"] == str(run.id)


async def test_publish_gates_on_draft_config_source_not_published(
    client, admin_headers, session_factory, monkeypatch,
):
    """A failing eval against the currently *published* config must not
    block publishing a draft that was never itself evaluated -- the gate
    always checks whatever config is actually about to go live."""
    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="live")
    await _seed_eval_run(session_factory, agent.id, config_source="published", passed=False)

    await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"system_prompt": "new draft prompt"},
    )

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})
    assert res.status_code == 200


async def test_publish_ignores_a_failing_eval_whose_config_hash_no_longer_matches(
    client, admin_headers, session_factory, monkeypatch,
):
    """Regression: config_source alone ("published") used to be enough to
    match an eval run to a publish -- a run's config_hash must now also
    match the config actually about to go live, or it's treated as if no
    eval had ever run at all (the same as a genuinely untested agent)."""
    await _seed_upload_settings(session_factory, monkeypatch)
    agent = await _seed_agent(session_factory, slug="hr", name="HR")

    await _seed_eval_run(session_factory, agent.id, config_source="published", passed=False, config_hash="stale-hash")

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})

    assert res.status_code == 200


async def test_restore_agent_version(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="current")
    async with session_factory() as session:
        v1 = AgentVersion(
            agent_settings_id=agent.id,
            version_number=1,
            config={"name": "HR", "system_prompt": "old prompt", "llm_model": "glm-5.2", "retrieval_top_k": 5, "retrieval_enabled": True, "web_search_enabled": False, "connected_sources": [], "tools": [], "is_orchestrator": False, "routes_to": [], "visibility": "all", "created_by": None, "allow_uploads": True, "allowed_users": [], "agent_type": "standard", "research_config": None},
            notes="v1",
        )
        session.add(v1)
        await session.commit()
        await session.refresh(v1)
    res = await client.post(
        f"/api/admin/agents/hr/restore/{v1.id}",
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["system_prompt"] == "old prompt"


async def test_publish_agent_version_snapshot_includes_currently_assigned_skills(
    client, admin_headers, session_factory, monkeypatch
):
    """skill_ids isn't a column on AgentSettings -- it lives on the AgentSkill
    join table -- so the version snapshot has to query it separately or every
    stored AgentVersion.config silently omits skills (see snapshot_agent_config)."""
    from sqlalchemy import select
    from app.models import AgentSkill, Skill

    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR")

    async with session_factory() as session:
        skill = Skill(name="Shared Skill", description="d", content="c", scope="shared", created_by="a@example.com")
        session.add(skill)
        await session.commit()
        await session.refresh(skill)
        session.add(AgentSkill(agent_slug="hr", skill_id=skill.id))
        await session.commit()
        skill_id = str(skill.id)

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={"notes": "v1"})
    assert res.status_code == 200

    async with session_factory() as session:
        version = await session.scalar(select(AgentVersion).where(AgentVersion.version_number == 1))
        assert version.config["skill_ids"] == [skill_id]


async def test_restore_agent_version_restores_skill_assignments(client, admin_headers, session_factory):
    """Rolling back to a version must restore that version's skill_ids too --
    otherwise the currently-assigned set silently survives a rollback,
    contradicting the endpoint's own "rollback" docstring."""
    from sqlalchemy import select
    from app.models import AgentSkill, Skill

    agent = await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="current")

    async with session_factory() as session:
        skill_a = Skill(name="Skill A", description="d", content="c", scope="shared", created_by="a@example.com")
        skill_b = Skill(name="Skill B", description="d", content="c", scope="shared", created_by="a@example.com")
        session.add_all([skill_a, skill_b])
        await session.commit()
        await session.refresh(skill_a)
        await session.refresh(skill_b)
        skill_a_id = str(skill_a.id)

        v1 = AgentVersion(
            agent_settings_id=agent.id,
            version_number=1,
            config={"name": "HR", "system_prompt": "old prompt", "skill_ids": [skill_a_id]},
            notes="v1",
        )
        session.add(v1)
        # Live state has since diverged from v1: skill_a unassigned, skill_b assigned.
        session.add(AgentSkill(agent_slug="hr", skill_id=skill_b.id))
        await session.commit()
        await session.refresh(v1)

    res = await client.post(f"/api/admin/agents/hr/restore/{v1.id}", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["system_prompt"] == "old prompt"

    async with session_factory() as session:
        links = (await session.execute(select(AgentSkill).where(AgentSkill.agent_slug == "hr"))).scalars().all()
        assert [str(link.skill_id) for link in links] == [skill_a_id]


async def test_restore_nonexistent_version(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr")
    import uuid
    res = await client.post(
        f"/api/admin/agents/hr/restore/{uuid.uuid4()}",
        headers=admin_headers,
    )
    assert res.status_code == 404


async def test_discard_draft(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR", system_prompt="live")
    await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"system_prompt": "draft"},
    )
    res = await client.post(
        "/api/admin/agents/hr/discard-draft",
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["draft_config"] is None


async def test_get_agent_version_detail(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    async with session_factory() as session:
        v1 = AgentVersion(agent_settings_id=agent.id, version_number=1, config={"name": "HR"}, notes="v1")
        session.add(v1)
        await session.commit()
        await session.refresh(v1)
    res = await client.get(f"/api/admin/agents/hr/versions/{v1.id}", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["version_number"] == 1
    assert res.json()["config"]["name"] == "HR"


async def test_create_agent_uploads_not_configured(client, admin_headers):
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "upload-agent", "name": "Upload", "allow_uploads": True},
    )
    assert res.status_code == 400
    assert "upload" in res.json()["detail"].lower()


# ---------------------------------------------------------------------------
# _validate_upload_settings sub-branches
# ---------------------------------------------------------------------------


async def test_create_agent_uploads_settings_disabled(client, admin_headers, session_factory):
    async with session_factory() as session:
        us = UploadSettings(enabled=False)
        session.add(us)
        await session.commit()

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "upload-agent", "name": "Upload", "allow_uploads": True},
    )
    assert res.status_code == 400
    assert "not globally enabled" in res.json()["detail"].lower()


async def test_create_agent_uploads_no_s3_connector(client, admin_headers, session_factory):
    async with session_factory() as session:
        us = UploadSettings(enabled=True)
        session.add(us)
        await session.commit()

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "upload-agent", "name": "Upload", "allow_uploads": True},
    )
    assert res.status_code == 400
    assert "no s3 connector" in res.json()["detail"].lower()


async def test_create_agent_uploads_no_bucket(client, admin_headers, session_factory):
    async with session_factory() as session:
        secret = Secret(slug="s3-secret", name="S3", secret_type="s3", credentials_encrypted="enc")
        session.add(secret)
        await session.flush()
        conn = Connector(slug="s3-conn", name="S3", connector_type="s3", secret_id=secret.id)
        session.add(conn)
        await session.commit()
        await session.refresh(conn)
        us = UploadSettings(enabled=True, s3_connector_id=conn.id, s3_bucket="")
        session.add(us)
        await session.commit()

    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "upload-agent", "name": "Upload", "allow_uploads": True},
    )
    assert res.status_code == 400
    assert "bucket" in res.json()["detail"].lower()


async def test_save_draft_uploads_not_configured(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.post(
        "/api/admin/agents/hr/draft",
        headers=admin_headers,
        json={"allow_uploads": True},
    )
    assert res.status_code == 400
    assert "upload" in res.json()["detail"].lower()


# ---------------------------------------------------------------------------
# sovereignty enforcement
# ---------------------------------------------------------------------------


async def test_create_agent_rejects_non_sovereign_model(client, admin_headers, session_factory):
    """Default (no LLMSettings row) sovereignty profile is eu_sovereign,
    which does not include the frontier-only "gpt-5.6-sol" model."""
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "sov-agent", "name": "Sov", "llm_model": "gpt-5.6-sol", "allow_uploads": False},
    )
    assert res.status_code == 422
    assert "sovereignty" in res.json()["detail"].lower()


async def test_update_agent_rejects_non_sovereign_model(client, admin_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR")
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"llm_model": "gpt-5.6-sol"},
    )
    assert res.status_code == 422


async def test_publish_rejects_non_sovereign_model_from_draft(client, admin_headers, session_factory, monkeypatch):
    """A draft can carry a model id straight through model_dump into
    draft_config without going through update_agent_setting's own guard --
    publish must re-check sovereignty on whatever's about to go live."""
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR")
    async with session_factory() as session:
        from sqlalchemy import select

        row = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "hr"))
        row.draft_config = {"llm_model": "gpt-5.6-sol"}
        await session.commit()

    res = await client.post("/api/admin/agents/hr/publish", headers=admin_headers, json={})
    assert res.status_code == 422


async def test_restore_rejects_non_sovereign_model(client, admin_headers, session_factory):
    agent = await _seed_agent(session_factory, slug="hr", name="HR")
    async with session_factory() as session:
        v1 = AgentVersion(
            agent_settings_id=agent.id,
            version_number=1,
            config={"name": "HR", "llm_model": "gpt-5.6-sol"},
            notes="v1",
        )
        session.add(v1)
        await session.commit()
        await session.refresh(v1)

    res = await client.post(f"/api/admin/agents/hr/restore/{v1.id}", headers=admin_headers)
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# agent_type change blocked by an enabled workflow
# ---------------------------------------------------------------------------


async def test_update_agent_type_blocked_by_enabled_workflow(client, admin_headers, session_factory):
    from app.models import AgentWorkflow

    await _seed_agent(session_factory, slug="hr", name="HR", agent_type="standard")
    async with session_factory() as session:
        wf = AgentWorkflow(slug="main", name="WF", enabled=True, definition={"nodes": [], "edges": []}, assigned_agent_slugs=["hr"])
        session.add(wf)
        await session.commit()

    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"agent_type": "deep_research"},
    )
    assert res.status_code == 422
    assert "workflow" in res.json()["detail"].lower()


async def test_update_agent_type_allowed_when_workflow_disabled(client, admin_headers, session_factory):
    from app.models import AgentWorkflow

    await _seed_agent(session_factory, slug="hr", name="HR", agent_type="standard")
    async with session_factory() as session:
        wf = AgentWorkflow(slug="main", name="WF", enabled=False, definition={"nodes": [], "edges": []}, assigned_agent_slugs=["hr"])
        session.add(wf)
        await session.commit()

    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"agent_type": "deep_research"},
    )
    assert res.status_code == 200
    assert res.json()["agent_type"] == "deep_research"


# ---------------------------------------------------------------------------
# connected_sources -> retrieval_enabled auto-toggle
# ---------------------------------------------------------------------------


async def test_create_agent_with_connected_sources_enables_retrieval(client, admin_headers, session_factory):
    res = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={"slug": "rag-agent", "name": "RAG", "connected_sources": ["some-source"], "allow_uploads": False},
    )
    assert res.status_code == 201
    assert res.json()["retrieval_enabled"] is True


async def test_update_agent_clearing_connected_sources_disables_retrieval(client, admin_headers, session_factory):
    await _seed_agent(
        session_factory, slug="hr", name="HR", connected_sources=["src"], retrieval_enabled=True
    )
    res = await client.put(
        "/api/admin/agents/hr",
        headers=admin_headers,
        json={"connected_sources": []},
    )
    assert res.status_code == 200
    assert res.json()["retrieval_enabled"] is False


# ---------------------------------------------------------------------------
# versions: not-found edge cases
# ---------------------------------------------------------------------------


async def test_list_agent_versions_nonexistent_agent(client, admin_headers):
    res = await client.get("/api/admin/agents/nonexistent/versions", headers=admin_headers)
    assert res.status_code == 404


async def test_get_agent_version_nonexistent_agent(client, admin_headers):
    import uuid

    res = await client.get(f"/api/admin/agents/nonexistent/versions/{uuid.uuid4()}", headers=admin_headers)
    assert res.status_code == 404


async def test_get_agent_version_wrong_agent(client, admin_headers, session_factory):
    """A version id that exists but belongs to a different agent must 404,
    not leak another agent's config through this agent's slug."""
    agent_a = await _seed_agent(session_factory, slug="agent-a", name="A")
    await _seed_agent(session_factory, slug="agent-b", name="B")
    async with session_factory() as session:
        v1 = AgentVersion(agent_settings_id=agent_a.id, version_number=1, config={"name": "A"}, notes="v1")
        session.add(v1)
        await session.commit()
        await session.refresh(v1)

    res = await client.get(f"/api/admin/agents/agent-b/versions/{v1.id}", headers=admin_headers)
    assert res.status_code == 404


async def test_discard_draft_nonexistent_agent(client, admin_headers):
    res = await client.post("/api/admin/agents/nonexistent/discard-draft", headers=admin_headers)
    assert res.status_code == 404


async def test_agent_labels_returns_slug_and_name_only(
    client, admin_headers, session_factory, monkeypatch,
):
    await _seed_upload_settings(session_factory, monkeypatch)
    await _seed_agent(session_factory, slug="hr", name="HR Agent")

    res = await client.get("/api/admin/agents/labels", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body == [{"id": body[0]["id"], "slug": "hr", "name": "HR Agent"}]
    assert "system_prompt" not in body[0]


async def test_agent_labels_accessible_to_analyst(client, analyst_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR Agent")

    res = await client.get("/api/admin/agents/labels", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_cannot_read_full_agent_settings(client, analyst_headers, session_factory):
    await _seed_agent(session_factory, slug="hr", name="HR Agent")

    res = await client.get("/api/admin/agents", headers=analyst_headers)
    assert res.status_code == 403
