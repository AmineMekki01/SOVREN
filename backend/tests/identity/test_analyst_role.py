"""Tests for the AnalystUser dependency (app.api.deps.require_admin_ai_admin_or_analyst)."""
import pytest

pytestmark = pytest.mark.asyncio


async def test_analyst_role_can_be_created_and_authenticates(client, analyst_headers):
    """Sanity check that the analyst_headers fixture produces a working,
    authenticated session -- every other test in this plan depends on it."""
    res = await client.get("/api/auth/me", headers=analyst_headers)
    assert res.status_code == 200
    assert res.json()["role"] == "analyst"
