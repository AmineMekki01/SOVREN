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
async def test_response_carries_no_customer_content(client, staff_headers, a_tenant):
    """The load-bearing guarantee: platform staff see totals, never content.

    If someone later adds a field carrying message text, document bodies or
    user emails to satisfy a support request, this fails. That is the point,
    widening the bypass should be a deliberate, reviewed decision.

    Requires `a_tenant` so the response is non-empty -- an empty roster would
    make the loop below run zero times and this guarantee would silently
    never be checked.
    """
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    assert r.status_code == 200
    assert r.json(), "expected at least one tenant row to actually exercise this guarantee"

    allowed_top = {
        "id", "slug", "name", "status", "created_at",
        "sovereignty_profile", "metrics", "billing", "workflow_http_timeout_max_seconds",
    }
    allowed_metrics = {
        "users", "conversations", "messages", "documents",
        "tokens_30d", "cost_30d_usd", "credits_used_30d", "credits_value_eur_30d",
        "last_activity_at",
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
    assert b["contract_price_eur"] == 0
    assert b["mrr_eur"] == 0
    assert b["margin_pct"] is None


@pytest.mark.asyncio
async def test_mrr_is_the_contract_price(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": 300},
    )
    assert r.status_code == 200

    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    b, seats = row["billing"], row["metrics"]["users"]
    assert b["seats"] == seats
    assert b["mrr_eur"] == pytest.approx(300)


@pytest.mark.asyncio
async def test_margin_is_revenue_minus_converted_cogs(client, staff_headers, a_tenant):
    """COGS is tracked in USD but revenue is EUR, so margin must convert.
    Comparing the two raw would overstate margin by roughly the FX gap."""
    from app.core.config import settings

    await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": 200},
    )
    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    b, m = row["billing"], row["metrics"]

    assert b["fx_rate"] == settings.usd_to_eur_rate
    assert b["cogs_30d_eur"] == pytest.approx(m["cost_30d_usd"] * b["fx_rate"], abs=0.01)
    assert b["margin_eur"] == pytest.approx(b["mrr_eur"] - b["cogs_30d_eur"], abs=0.01)


@pytest.mark.asyncio
async def test_updating_contract_price_provisions_the_tenant_credit_plan(client, staff_headers, a_tenant, session_factory):
    """The euros a tenant pays literally buy their Sovren credits -- setting
    the contract price is how a tenant's credit pool gets funded, not a
    separate manual step."""
    from sqlalchemy import select

    from app.core.pricing import eur_to_credits
    from app.models import TenantCreditPlan

    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": 200},
    )
    assert r.status_code == 200

    async with session_factory() as session:
        plan = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == a_tenant))
    assert plan is not None
    assert plan.monthly_credits == eur_to_credits(200)


@pytest.mark.asyncio
async def test_updating_contract_price_preserves_alert_threshold_but_disables_legacy_overage(
    client, staff_headers, a_tenant, session_factory,
):
    """Re-pricing preserves the alert threshold but cannot re-enable an
    unlimited-spend flag while overage invoicing does not exist."""
    from sqlalchemy import select

    from app.core.pricing import eur_to_credits
    from app.models import TenantCreditPlan

    async with session_factory() as session:
        session.add(TenantCreditPlan(
            tenant_id=a_tenant, monthly_credits=1, alert_threshold_pct=95, overage_enabled=True,
        ))
        await session.commit()

    await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": 200},
    )

    async with session_factory() as session:
        plan = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == a_tenant))
    assert plan.monthly_credits == eur_to_credits(200)
    assert plan.alert_threshold_pct == 95
    assert plan.overage_enabled is False


@pytest.mark.asyncio
async def test_credit_preview_reports_used_and_new_cap(client, staff_headers, a_tenant, session_factory):
    """The preview must show this calendar month's already-accrued usage
    against the proposed new cap, not the 30-day rolling figure the tenant
    list uses elsewhere -- that's a different window from what actually
    gates a cutoff."""
    import uuid as uuid_mod

    from app.core.pricing import COST_MARKUP, credits_to_eur, eur_to_credits
    from app.core.config import settings
    from app.models import TokenUsage

    spend_usd = credits_to_eur(300) / settings.usd_to_eur_rate / COST_MARKUP
    async with session_factory() as session:
        session.add(TokenUsage(
            tenant_id=a_tenant, user_id=uuid_mod.uuid4(), agent_slug="hr", model="m",
            input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_usd=spend_usd,
        ))
        await session.commit()

    r = await client.get(
        f"/api/platform/tenants/{a_tenant}/credit-preview",
        headers=staff_headers,
        params={"contract_price_eur": 500},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["used_eur"] == pytest.approx(credits_to_eur(300), abs=0.01)
    assert body["new_monthly_credits"] == eur_to_credits(500)
    assert body["new_cap_eur"] == pytest.approx(credits_to_eur(eur_to_credits(500)), abs=0.01)


@pytest.mark.asyncio
async def test_credit_preview_flags_a_downgrade_that_would_immediately_cut_off_the_tenant(
    client, staff_headers, a_tenant, session_factory
):
    import uuid as uuid_mod

    from app.core.pricing import COST_MARKUP, credits_to_eur
    from app.core.config import settings
    from app.models import TokenUsage

    # Already spent the equivalent of 300 credits this month.
    spend_usd = credits_to_eur(300) / settings.usd_to_eur_rate / COST_MARKUP
    async with session_factory() as session:
        session.add(TokenUsage(
            tenant_id=a_tenant, user_id=uuid_mod.uuid4(), agent_slug="hr", model="m",
            input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_usd=spend_usd,
        ))
        await session.commit()

    # Proposed new price only buys 100 credits -- below what's already used.
    r = await client.get(
        f"/api/platform/tenants/{a_tenant}/credit-preview",
        headers=staff_headers,
        params={"contract_price_eur": 1},
    )
    assert r.status_code == 200
    assert r.json()["would_exceed_cap"] is True


@pytest.mark.asyncio
async def test_credit_preview_does_not_flag_a_cap_still_above_usage(client, staff_headers, a_tenant):
    r = await client.get(
        f"/api/platform/tenants/{a_tenant}/credit-preview",
        headers=staff_headers,
        params={"contract_price_eur": 500},
    )
    assert r.status_code == 200
    assert r.json()["would_exceed_cap"] is False


@pytest.mark.asyncio
async def test_credit_preview_never_advertises_a_legacy_overage_setting(
    client, staff_headers, a_tenant, session_factory
):
    from app.core.pricing import credits_to_eur
    from app.models import TenantCreditPlan

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=a_tenant, monthly_credits=4000, overage_enabled=True))
        await session.commit()

    r = await client.get(
        f"/api/platform/tenants/{a_tenant}/credit-preview",
        headers=staff_headers,
        params={"contract_price_eur": 500},
    )
    body = r.json()
    assert body["current_cap_eur"] == pytest.approx(credits_to_eur(4000), abs=0.01)
    assert body["overage_enabled"] is False


@pytest.mark.asyncio
async def test_credit_preview_unknown_tenant_is_404(client, staff_headers):
    import uuid as uuid_mod

    r = await client.get(
        f"/api/platform/tenants/{uuid_mod.uuid4()}/credit-preview",
        headers=staff_headers,
        params={"contract_price_eur": 500},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_customer_admin_cannot_preview_credit_change(client, admin_headers, a_tenant):
    r = await client.get(
        f"/api/platform/tenants/{a_tenant}/credit-preview",
        headers=admin_headers,
        params={"contract_price_eur": 500},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_tenant_metrics_include_sovren_credit_figures(client, staff_headers, a_tenant, session_factory):
    import uuid as uuid_mod

    from app.core.pricing import COST_MARKUP, credits_to_eur
    from app.core.config import settings
    from app.models import TokenUsage

    # Seed a USD spend that converts to exactly 500 billed credits via the
    # fx rate and the cost markup.
    spend_usd = credits_to_eur(500) / settings.usd_to_eur_rate / COST_MARKUP
    async with session_factory() as session:
        session.add(TokenUsage(
            tenant_id=a_tenant, user_id=uuid_mod.uuid4(), agent_slug="hr", model="m",
            input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_usd=spend_usd,
        ))
        await session.commit()

    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(t for t in r.json() if t["id"] == str(a_tenant))
    m = row["metrics"]
    assert m["credits_used_30d"] == 500
    assert m["credits_value_eur_30d"] == pytest.approx(credits_to_eur(500), abs=0.01)


@pytest.mark.asyncio
async def test_negative_prices_are_rejected(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": -50},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_contract_price_below_minimum_is_rejected(client, staff_headers, a_tenant):
    """A nonzero contract must clear the sales-assisted-account floor -- a
    tiny price wouldn't cover the cost of landing and supporting it."""
    from app.core.pricing import MIN_CONTRACT_PRICE_EUR

    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": MIN_CONTRACT_PRICE_EUR - 1},
    )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_contract_price_of_zero_is_still_allowed_below_the_minimum(client, staff_headers, a_tenant):
    """Zero means "no contract negotiated yet", a distinct state from "the
    cheapest possible plan" -- the floor must not block it."""
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": 0},
    )
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_contract_price_at_the_minimum_is_accepted(client, staff_headers, a_tenant):
    from app.core.pricing import MIN_CONTRACT_PRICE_EUR

    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=staff_headers,
        json={"contract_price_eur": MIN_CONTRACT_PRICE_EUR},
    )
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_customer_admin_cannot_set_pricing(client, admin_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/billing",
        headers=admin_headers,
        json={"contract_price_eur": 0},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_platform_staff_can_set_a_tenant_only_workflow_http_timeout_limit(client, staff_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/workflow-http-settings",
        headers=staff_headers,
        json={"max_timeout_seconds": 300},
    )
    assert r.status_code == 200
    assert r.json()["workflow_http_timeout_max_seconds"] == 300

    r = await client.get("/api/platform/tenants", headers=staff_headers)
    row = next(item for item in r.json() if item["id"] == str(a_tenant))
    assert row["workflow_http_timeout_max_seconds"] == 300


@pytest.mark.asyncio
async def test_customer_admin_cannot_set_workflow_http_timeout_limit(client, admin_headers, a_tenant):
    r = await client.patch(
        f"/api/platform/tenants/{a_tenant}/workflow-http-settings",
        headers=admin_headers,
        json={"max_timeout_seconds": 300},
    )
    assert r.status_code == 403


@pytest.mark.pg
async def test_update_tenant_billing_provisions_credit_plan_for_a_different_tenant(pg_session_factory, monkeypatch):
    """Real bug, only reproducible against real Postgres RLS (SQLite can't
    enforce it, which is exactly why the whole rest of this file -- including
    test_contract_price_at_the_minimum_is_accepted, which exercises the same
    INSERT path -- never caught it).

    update_tenant_billing used to take a tenant-scoped DbSession. A platform
    staff member's own JWT carries THEIR tenant_id, so that session's
    app.tenant_id gets set to the staff member's own tenant -- not the
    tenant_id in the URL, which is essentially always a different tenant.
    Writing a TenantCreditPlan row for that other tenant then violates the
    RLS policy on every real request. Confirms the broken shape still fails
    this way, and that the fixed endpoint (PlatformDb, no tenant scoping)
    succeeds across tenants.
    """
    import uuid
    from sqlalchemy import select
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.platform.routers import tenants as tenants_router
    from app.domains.platform.schemas import TenantBillingUpdate
    from app.models import Tenant, TenantCreditPlan

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)

    staff_tenant_id = uuid.uuid4()
    target_tenant_id = uuid.uuid4()
    async with pg_session_factory() as s:
        s.add_all([
            Tenant(id=staff_tenant_id, slug="staff-home", name="Staff Home"),
            Tenant(id=target_tenant_id, slug="acme-pg", name="Acme PG"),
        ])
        await s.commit()

    token = set_current_tenant(staff_tenant_id)
    try:
        with pytest.raises(Exception):
            async with db_session.tenant_scoped_session() as scoped_db:
                await tenants_router.update_tenant_billing(
                    tenant_id=target_tenant_id,
                    body=TenantBillingUpdate(contract_price_eur=500),
                    user=None,
                    db=scoped_db,
                )
    finally:
        reset_current_tenant(token)

    token = set_current_tenant(staff_tenant_id)
    try:
        async with pg_session_factory() as platform_db:
            result = await tenants_router.update_tenant_billing(
                tenant_id=target_tenant_id,
                body=TenantBillingUpdate(contract_price_eur=500),
                user=None,
                db=platform_db,
            )
    finally:
        reset_current_tenant(token)

    assert result.billing.contract_price_eur == 500

    async with pg_session_factory() as s:
        plan = await s.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == target_tenant_id))
        assert plan is not None
        assert plan.monthly_credits > 0


def test_update_tenant_billing_is_wired_to_the_platform_db_dependency():
    """The test above calls update_tenant_billing directly with an explicit
    `db` argument, so it can't see which dependency FastAPI actually
    resolves -- passing PlatformDb explicitly would look identical to
    passing DbSession explicitly. This is the one guard that would catch
    someone reverting the annotation back to DbSession, which is exactly
    what broke this endpoint for every tenant but the operator's own."""
    import inspect
    from app.api.deps import PlatformDb
    from app.domains.platform.routers.tenants import update_tenant_billing

    assert inspect.signature(update_tenant_billing).parameters["db"].annotation is PlatformDb
