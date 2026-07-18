"""Platform tenant roster: access control, aggregates, and the content boundary."""

import pytest

from app.core.security import create_access_token
from app.models.user import UserRole


@pytest.fixture
async def a_tenant(session_factory):
    """A tenant to act on. The default fixtures create users but no tenant row, so the suspend path would otherwise go untested."""
    import uuid as _uuid

    from app.models import Tenant

    async with session_factory() as session:
        tenant = Tenant(id=_uuid.uuid4(), slug="acme-test", name="Acme Test")
        session.add(tenant)
        await session.commit()
        await session.refresh(tenant)
        return tenant.id


@pytest.fixture
async def staff_headers(client, session_factory) -> dict[str, str]:
    from app.core.security import hash_password
    from app.models.user import User

    async with session_factory() as session:
        user = User(
            email="staff@sovren.fr",
            password_hash=hash_password("password123"),
            role=UserRole.ADMIN,
            is_platform_staff=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


@pytest.mark.asyncio
async def test_customer_admin_cannot_see_the_tenant_roster(client, admin_headers):
    """A customer's own admin must never see other companies exist."""
    r = await client.get("/api/platform/tenants", headers=admin_headers)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_unauthenticated_is_rejected(client):
    r = await client.get("/api/platform/tenants")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_staff_can_list_tenants_with_metrics(client, staff_headers):
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    assert r.status_code == 200
    for t in r.json():
        assert "metrics" in t
        assert set(t["metrics"]) >= {"users", "conversations", "documents", "tokens_30d"}


@pytest.mark.asyncio
async def test_response_carries_no_customer_content(client, staff_headers):
    """The load-bearing guarantee: platform staff see totals, never content.

    If someone later adds a field carrying message text, document bodies or
    user emails to satisfy a support request, this fails. That is the point,
    widening the bypass should be a deliberate, reviewed decision.
    """
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    assert r.status_code == 200

    allowed_top = {
        "id", "slug", "name", "status", "created_at",
        "sovereignty_profile", "metrics",
    }
    allowed_metrics = {
        "users", "conversations", "messages", "documents",
        "tokens_30d", "cost_30d_usd", "last_activity_at",
    }
    for t in r.json():
        assert set(t) <= allowed_top, f"unexpected field(s): {set(t) - allowed_top}"
        assert set(t["metrics"]) <= allowed_metrics


@pytest.mark.asyncio
async def test_suspend_and_reactivate(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}", headers=staff_headers, json={"status": "suspended"}
    )
    assert r.status_code == 200
    assert r.json()["status"] == "suspended"

    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}", headers=staff_headers, json={"status": "active"}
    )
    assert r.json()["status"] == "active"


@pytest.mark.asyncio
async def test_invalid_status_is_rejected(client, staff_headers, a_tenant):
    """Only the two real states. 'deleted' must not be reachable via a status
    change -- deletion needs a purge flow, not a string."""
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}", headers=staff_headers, json={"status": "deleted"}
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_unknown_tenant_is_404(client, staff_headers):
    import uuid

    r = await client.patch(
        f"/api/platform/tenants/{uuid.uuid4()}",
        headers=staff_headers,
        json={"status": "suspended"},
    )
    assert r.status_code == 404


def test_no_delete_endpoint_exists():
    """Deleting a tenant would destroy a customer's whole workspace behind one
    click, and needs a purge flow across Postgres, Qdrant and Langfuse — not a
    DELETE route someone can reach by accident."""
    from app.api.platform_tenants import router

    methods = {m for route in router.routes for m in getattr(route, "methods", set())}
    assert "DELETE" not in methods
