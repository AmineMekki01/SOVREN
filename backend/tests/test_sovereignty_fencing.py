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
    from app.agents.catalogue import CATALOGUE, is_available

    r = await client.get("/api/admin/agents/models", headers=admin_headers)
    offered = {m["name"] for m in r.json()}
    unusable = {e.id for e in CATALOGUE if not is_available(e)}

    assert not (offered & unusable), f"offered models with no key: {offered & unusable}"
