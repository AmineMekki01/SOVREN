import pytest


FULL_BODY = {
    "tracing_mode": "full",
}


@pytest.mark.asyncio
async def test_default_profile_is_eu_sovereign(client, admin_headers):
    """A tenant who never touches the setting gets the stronger guarantee.
    Defaulting the other way would silently place new customers under US
    jurisdiction."""
    r = await client.get("/api/admin/llm-settings", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["sovereignty_profile"] == "eu_sovereign"


@pytest.mark.asyncio
async def test_profile_can_be_switched_to_frontier(client, admin_headers):
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={**FULL_BODY, "sovereignty_profile": "frontier_eu_resident"},
    )
    assert r.status_code == 200
    assert r.json()["sovereignty_profile"] == "frontier_eu_resident"


@pytest.mark.asyncio
async def test_invalid_profile_is_rejected(client, admin_headers):
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={**FULL_BODY, "sovereignty_profile": "whatever-i-like"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_models_endpoint_is_fenced_to_eu_sovereign_by_default(client, admin_headers):
    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    assert r.status_code == 200
    ids = {m["name"] for m in r.json()}
    assert "gpt-5.6-sol" not in ids, "US model offered to an eu_sovereign tenant"
    assert "claude-opus-4-8" not in ids
    assert "glm-5.2" in ids


@pytest.mark.asyncio
async def test_models_endpoint_offers_frontier_after_switching(client, admin_headers):
    await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={**FULL_BODY, "sovereignty_profile": "frontier_eu_resident"},
    )
    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    ids = {m["name"] for m in r.json()}
    assert "gpt-5.6-sol" in ids
    assert "glm-5.2" not in ids


@pytest.mark.asyncio
async def test_eval_judge_model_can_be_set_within_profile(client, admin_headers):
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={**FULL_BODY, "sovereignty_profile": "eu_sovereign", "eval_judge_model": "glm-5.2"},
    )
    assert r.status_code == 200
    assert r.json()["eval_judge_model"] == "glm-5.2"


@pytest.mark.asyncio
async def test_eval_judge_model_outside_profile_is_rejected(client, admin_headers):
    """Same guard as agent model selection: the eval judge sends real
    question/answer/context data to whatever provider it calls, so it must
    not bypass the tenant's own sovereignty commitment."""
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={**FULL_BODY, "sovereignty_profile": "eu_sovereign", "eval_judge_model": "gpt-5.6-sol"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_eval_judge_model_defaults_to_unset(client, admin_headers):
    r = await client.get("/api/admin/llm-settings", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["eval_judge_model"] is None


@pytest.mark.asyncio
async def test_every_option_carries_a_jurisdiction_label(client, admin_headers):
    """The legal position must be visible at the point of choosing a model."""
    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    for m in r.json():
        assert m["jurisdiction"], f"{m['name']} has no jurisdiction label"


@pytest.mark.asyncio
async def test_models_without_a_configured_key_are_hidden(client, admin_headers):
    """A model whose API key is unset must never be offered -- selecting one
    would 500 on first use. Asserted against live config rather than a
    hardcoded id, so adding a key does not break the test."""
    from app.domains.agents.catalogue import CATALOGUE, is_available

    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    offered = {m["name"] for m in r.json()}
    unusable = {e.id for e in CATALOGUE if not is_available(e)}

    assert not (offered & unusable), f"offered models with no key: {offered & unusable}"


@pytest.mark.asyncio
async def test_create_agent_rejects_a_model_outside_the_tenant_profile(client, admin_headers):
    """The models-list endpoint only ever *offers* compliant choices -- this
    proves the create endpoint itself refuses a non-compliant id too, so a
    caller bypassing the UI dropdown can't slip one through."""
    r = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "frontier-model-agent",
            "name": "Frontier",
            "llm_model": "gpt-5.6-sol",
            "allow_uploads": False,
        },
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_update_agent_rejects_a_model_outside_the_tenant_profile(
    client, admin_headers, session_factory
):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="update-model-test", name="Update Test"))
        await session.commit()

    r = await client.put(
        "/api/admin/agents/update-model-test",
        headers=admin_headers,
        json={"llm_model": "claude-opus-4-8"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_save_draft_rejects_a_model_outside_the_tenant_profile(
    client, admin_headers, session_factory
):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="draft-model-test", name="Draft Test", is_published=True))
        await session.commit()

    r = await client.post(
        "/api/admin/agents/draft-model-test/draft",
        headers=admin_headers,
        json={"llm_model": "gpt-5.6-terra"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_publish_rejects_config_drift_after_a_profile_change(
    client, admin_headers, session_factory
):
    """A live row can end up carrying a non-compliant model if the tenant's
    sovereignty profile changed after it was saved (or via a path this
    fencing didn't yet cover) -- publish is the final gate before that config
    actually runs, so it must catch this even when create/update didn't."""
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="drift-test", name="Drift Test", llm_model="gpt-5.6-sol", allow_uploads=False,
        ))
        await session.commit()

    r = await client.post(
        "/api/admin/agents/drift-test/publish",
        headers=admin_headers,
        json={},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_include_sovereign_models_defaults_to_false(client, admin_headers):
    r = await client.get("/api/admin/llm-settings", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["include_sovereign_models"] is False


@pytest.mark.asyncio
async def test_frontier_tenant_can_opt_in_to_sovereign_models(client, admin_headers):
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={
            **FULL_BODY,
            "sovereignty_profile": "frontier_eu_resident",
            "include_sovereign_models": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["include_sovereign_models"] is True

    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    ids = {m["name"] for m in r.json()}
    assert "glm-5.2" in ids, "opted-in frontier tenant should see sovereign models"
    assert "gpt-5.6-sol" in ids, "opting in must not remove frontier models"


@pytest.mark.asyncio
async def test_sovereign_tenant_is_unaffected_by_the_flag(client, admin_headers):
    """The core asymmetry: even if a sovereign tenant somehow has the flag
    set true, they must never see a frontier model."""
    r = await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={
            **FULL_BODY,
            "sovereignty_profile": "eu_sovereign",
            "include_sovereign_models": True,
        },
    )
    assert r.status_code == 200

    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    ids = {m["name"] for m in r.json()}
    assert "gpt-5.6-sol" not in ids
    assert "claude-opus-4-8" not in ids


@pytest.mark.asyncio
async def test_opted_in_frontier_tenant_may_create_an_agent_on_a_sovereign_model(
    client, admin_headers,
):
    await client.put(
        "/api/admin/llm-settings",
        headers=admin_headers,
        json={
            **FULL_BODY,
            "sovereignty_profile": "frontier_eu_resident",
            "include_sovereign_models": True,
        },
    )
    r = await client.post(
        "/api/admin/agents",
        headers=admin_headers,
        json={
            "slug": "opted-in-sovereign-agent",
            "name": "Opted In",
            "llm_model": "glm-5.2",
            "allow_uploads": False,
        },
    )
    assert r.status_code in (200, 201)


@pytest.mark.asyncio
async def test_restore_version_rejects_a_model_outside_the_tenant_profile(
    client, admin_headers, session_factory
):
    """An old version snapshot can carry a model that was fine under a
    profile the tenant has since moved away from -- rollback must not
    silently reintroduce it."""
    from app.models import AgentSettings, AgentVersion

    async with session_factory() as session:
        agent = AgentSettings(
            slug="restore-model-test", name="Restore Test",
            llm_model="glm-5.2", allow_uploads=False, is_published=True,
        )
        session.add(agent)
        await session.flush()
        version = AgentVersion(
            agent_settings_id=agent.id,
            version_number=1,
            config={"llm_model": "gpt-5.6-sol", "allow_uploads": False},
            created_by="test@example.com",
        )
        session.add(version)
        await session.commit()
        version_id = str(version.id)

    r = await client.post(
        f"/api/admin/agents/restore-model-test/restore/{version_id}",
        headers=admin_headers,
        json={},
    )
    assert r.status_code == 422
