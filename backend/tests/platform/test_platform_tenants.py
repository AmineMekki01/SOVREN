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

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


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
    from app.domains.platform.routers.tenants import router

    methods = {m for route in router.routes for m in getattr(route, "methods", set())}
    assert "DELETE" not in methods


@pytest.mark.asyncio
async def test_purge_rejects_wrong_confirmation_slug(client, staff_headers, a_tenant, monkeypatch):
    from unittest.mock import MagicMock

    mock_delay = MagicMock()
    monkeypatch.setattr("app.domains.platform.tasks.purge_tenant.delay", mock_delay)

    r = await client.post(
        f"/api/platform/tenants/{a_tenant}/purge",
        headers=staff_headers,
        json={"confirm_slug": "not-the-right-slug"},
    )
    assert r.status_code == 400
    mock_delay.assert_not_called()


@pytest.mark.asyncio
async def test_purge_enqueues_task_on_matching_slug(client, staff_headers, a_tenant, monkeypatch):
    from unittest.mock import MagicMock

    fake_task = MagicMock()
    fake_task.id = "fake-task-id"
    mock_delay = MagicMock(return_value=fake_task)
    monkeypatch.setattr("app.domains.platform.tasks.purge_tenant.delay", mock_delay)

    r = await client.post(
        f"/api/platform/tenants/{a_tenant}/purge",
        headers=staff_headers,
        json={"confirm_slug": "acme-test"},
    )
    assert r.status_code == 200
    assert r.json() == {"task_id": "fake-task-id", "status": "queued"}
    mock_delay.assert_called_once_with(tenant_id=str(a_tenant))


@pytest.mark.asyncio
async def test_purge_unknown_tenant_is_404(client, staff_headers):
    import uuid

    r = await client.post(
        f"/api/platform/tenants/{uuid.uuid4()}/purge",
        headers=staff_headers,
        json={"confirm_slug": "whatever"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_purge_tenant_is_rate_limited(client, staff_headers, monkeypatch):
    import uuid
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_actions", "2/minute")
    # slowapi's default key_style="url" buckets by the full request path, so
    # every call must hit the exact same URL (same tenant id) to share a
    # bucket -- a fresh uuid per call would silently defeat the limiter.
    target = uuid.uuid4()

    for _ in range(2):
        r = await client.post(
            f"/api/platform/tenants/{target}/purge",
            headers=staff_headers,
            json={"confirm_slug": "whatever"},
        )
        assert r.status_code == 404

    r = await client.post(
        f"/api/platform/tenants/{target}/purge",
        headers=staff_headers,
        json={"confirm_slug": "whatever"},
    )
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_customer_admin_cannot_purge_a_tenant(client, admin_headers, a_tenant):
    r = await client.post(
        f"/api/platform/tenants/{a_tenant}/purge",
        headers=admin_headers,
        json={"confirm_slug": "acme-test"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_billing_defaults_to_zero(client, staff_headers, a_tenant):
    """A tenant with no negotiated contract bills nothing and reports no
    margin percentage — not 0%, which would read as a failing account."""
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    b = row["billing"]
    assert b["platform_fee_eur"] == 0
    assert b["seat_price_eur"] == 0
    assert b["mrr_eur"] == 0
    assert b["margin_pct"] is None


@pytest.mark.asyncio
async def test_mrr_is_platform_fee_plus_seats(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"platform_fee_eur": 300, "seat_price_eur": 40},
    )
    assert r.status_code == 200

    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    b, seats = row["billing"], row["metrics"]["users"]
    assert b["seats"] == seats
    assert b["mrr_eur"] == pytest.approx(300 + 40 * seats)


@pytest.mark.asyncio
async def test_margin_is_revenue_minus_converted_cogs(client, staff_headers, a_tenant):
    """COGS is tracked in USD but revenue is EUR, so margin must convert.
    Comparing the two raw would overstate margin by roughly the FX gap."""
    from app.core.config import settings

    await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"platform_fee_eur": 100, "seat_price_eur": 0},
    )
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    b, m = row["billing"], row["metrics"]

    assert b["fx_rate"] == settings.usd_to_eur_rate
    assert b["cogs_30d_eur"] == pytest.approx(m["cost_30d_usd"] * b["fx_rate"], abs=0.01)
    assert b["margin_eur"] == pytest.approx(b["mrr_eur"] - b["cogs_30d_eur"], abs=0.01)


@pytest.mark.asyncio
async def test_negative_prices_are_rejected(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"platform_fee_eur": -50, "seat_price_eur": 40},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_customer_admin_cannot_set_pricing(client, admin_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=admin_headers,
        json={"platform_fee_eur": 0, "seat_price_eur": 0},
    )
    assert r.status_code == 403
