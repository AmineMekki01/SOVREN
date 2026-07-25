"""AI Admin is a scoped role: full access to AIAdminUser-gated routes,
403 on the two routes that stay Admin-only (users, SSO)."""
import pytest

pytestmark = pytest.mark.asyncio


async def test_ai_admin_can_access_ai_admin_gated_route(client, ai_admin_headers):
    res = await client.get("/api/admin/agents/models", headers=ai_admin_headers)
    assert res.status_code == 200


async def test_ai_admin_cannot_access_user_management(client, ai_admin_headers):
    res = await client.get("/api/admin/users", headers=ai_admin_headers)
    assert res.status_code == 403


async def test_regular_admin_still_has_full_access(client, admin_headers):
    users_res = await client.get("/api/admin/users", headers=admin_headers)
    assert users_res.status_code == 200
    models_res = await client.get("/api/admin/agents/models", headers=admin_headers)
    assert models_res.status_code == 200


async def test_regular_user_still_gets_403_everywhere(client, auth_headers):
    res = await client.get("/api/admin/agents/models", headers=auth_headers)
    assert res.status_code == 403
