"""Platform-plane usage analytics: overall + per-tenant token consumption,
staff-only, unscoped by design (mirrors the tenant roster's own access model)."""

import uuid

import pytest

from app.core.security import create_access_token
from app.models.user import User, UserRole
from app.models import TokenUsage


@pytest.fixture
async def staff_headers(client, session_factory) -> dict[str, str]:
    from app.core.security import hash_password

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


@pytest.fixture
async def default_tenant_row(session_factory):
    """admin_headers' user is stamped with DEFAULT_TEST_TENANT but no
    matching tenants row exists by default -- needed since the summary query
    inner-joins Tenant to get its slug/name."""
    from tests.conftest import DEFAULT_TEST_TENANT

    from app.models import Tenant

    async with session_factory() as session:
        session.add(Tenant(id=DEFAULT_TEST_TENANT, slug="default-test", name="Default Test Co"))
        await session.commit()
    return DEFAULT_TEST_TENANT


async def test_cache_coverage_excludes_unreported_input_from_the_hit_rate(
    client, staff_headers, session_factory, default_tenant_row,
):
    async with session_factory() as db:
        for read, inputs in ((900, 1000), (0, 1000), (None, 10000)):
            db.add(TokenUsage(
                tenant_id=default_tenant_row, agent_slug="coding", model="fixture",
                input_tokens=inputs, output_tokens=10, total_tokens=inputs + 10,
                cache_read_tokens=read, cache_write_tokens=100 if read == 900 else None,
            ))
        await db.commit()
    response = await client.get("/api/platform/usage/summary", headers=staff_headers)
    assert response.status_code == 200
    cache = response.json()["cache_usage"]
    assert cache["reported_calls"] == 2 and cache["unreported_calls"] == 1
    assert cache["cache_read_tokens"] == 900 and cache["cache_write_tokens"] == 100
    assert cache["hit_rate_pct"] == 45


@pytest.fixture
async def other_tenant(session_factory):
    from app.models import Tenant

    tid = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tid, slug="other-co", name="Other Co"))
        await session.commit()
    return tid


async def _seed_usage(session_factory, tenant_id, *, tokens=150, cost=0.001, n=1):
    from app.core.security import hash_password
    from app.models import TokenUsage

    async with session_factory() as session:
        user = User(
            email=f"usage-{uuid.uuid4()}@example.com",
            password_hash=hash_password("password123"),
            tenant_id=tenant_id,
        )
        session.add(user)
        await session.flush()
        for _ in range(n):
            session.add(TokenUsage(
                tenant_id=tenant_id,
                user_id=user.id,
                agent_slug="hr",
                model="gpt-5.4-nano",
                input_tokens=tokens - 50 if tokens > 50 else 0,
                output_tokens=min(tokens, 50),
                total_tokens=tokens,
                estimated_cost_usd=cost,
            ))
        await session.commit()


@pytest.mark.asyncio
async def test_customer_admin_cannot_see_platform_usage(client, admin_headers):
    r = await client.get("/api/platform/usage/summary", headers=admin_headers)
    assert r.status_code == 403
    r = await client.get("/api/platform/usage/timeseries", headers=admin_headers)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_unauthenticated_is_rejected(client):
    r = await client.get("/api/platform/usage/summary")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_summary_aggregates_across_tenants(
    client, staff_headers, default_tenant_row, other_tenant, session_factory
):
    await _seed_usage(session_factory, default_tenant_row, tokens=150, cost=0.10)
    await _seed_usage(session_factory, other_tenant, tokens=300, cost=0.50)

    r = await client.get("/api/platform/usage/summary", headers=staff_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_tokens"] == 450
    assert data["total_requests"] == 2
    assert round(data["total_cost_usd"], 2) == 0.60

    by_tenant = {row["tenant_slug"]: row for row in data["by_tenant"]}
    assert by_tenant["default-test"]["tokens"] == 150
    assert by_tenant["other-co"]["tokens"] == 300
    # ordered by cost descending -- other-co (0.50) should come before default-test (0.10)
    assert [row["tenant_slug"] for row in data["by_tenant"]] == ["other-co", "default-test"]


@pytest.mark.asyncio
async def test_summary_includes_sovren_credit_figures_overall_and_per_tenant(
    client, staff_headers, default_tenant_row, other_tenant, session_factory
):
    """Real cost (what it's costing us) and the Sovren-credit value of that
    same spend (what it represents to the client) shown side by side, both
    overall and per tenant."""
    from app.core.pricing import COST_MARKUP, credits_to_eur
    from app.core.config import settings

    # Seed USD spends that convert to exactly 100/200 billed credits via the
    # fx rate and the cost markup.
    fx = settings.usd_to_eur_rate
    await _seed_usage(session_factory, default_tenant_row, tokens=150, cost=credits_to_eur(100) / fx / COST_MARKUP)
    await _seed_usage(session_factory, other_tenant, tokens=300, cost=credits_to_eur(200) / fx / COST_MARKUP)

    r = await client.get("/api/platform/usage/summary", headers=staff_headers)
    assert r.status_code == 200
    data = r.json()

    assert data["credits_used"] == 300
    assert data["credits_value_eur"] == pytest.approx(credits_to_eur(300), abs=0.01)

    by_tenant = {row["tenant_slug"]: row for row in data["by_tenant"]}
    assert by_tenant["default-test"]["credits"] == 100
    assert by_tenant["other-co"]["credits"] == 200
    assert by_tenant["default-test"]["credits_value_eur"] == pytest.approx(credits_to_eur(100), abs=0.01)


@pytest.mark.asyncio
async def test_summary_can_filter_to_a_single_tenant(
    client, staff_headers, default_tenant_row, other_tenant, session_factory
):
    await _seed_usage(session_factory, default_tenant_row, tokens=150)
    await _seed_usage(session_factory, other_tenant, tokens=300)

    r = await client.get(
        f"/api/platform/usage/summary?tenant_id={other_tenant}", headers=staff_headers
    )
    assert r.status_code == 200
    data = r.json()
    assert data["total_tokens"] == 300
    assert len(data["by_tenant"]) == 1
    assert data["by_tenant"][0]["tenant_slug"] == "other-co"


@pytest.mark.asyncio
async def test_summary_date_filter(client, staff_headers, default_tenant_row, session_factory):
    await _seed_usage(session_factory, default_tenant_row, tokens=150)

    r = await client.get(
        "/api/platform/usage/summary?start_date=2000-01-01T00:00:00&end_date=2000-12-31T00:00:00",
        headers=staff_headers,
    )
    assert r.status_code == 200
    assert r.json()["total_requests"] == 0


@pytest.mark.asyncio
async def test_summary_empty_has_no_tenants(client, staff_headers):
    r = await client.get("/api/platform/usage/summary", headers=staff_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_tokens"] == 0
    assert data["by_tenant"] == []


@pytest.mark.asyncio
async def test_timeseries_aggregates_across_tenants(
    client, staff_headers, default_tenant_row, other_tenant, session_factory
):
    await _seed_usage(session_factory, default_tenant_row, tokens=100)
    await _seed_usage(session_factory, other_tenant, tokens=200)

    r = await client.get("/api/platform/usage/timeseries?days=7", headers=staff_headers)
    assert r.status_code == 200
    points = r.json()
    assert len(points) == 1
    assert points[0]["total_tokens"] == 300
    assert points[0]["request_count"] == 2


@pytest.mark.asyncio
async def test_timeseries_can_filter_to_a_single_tenant(
    client, staff_headers, default_tenant_row, other_tenant, session_factory
):
    await _seed_usage(session_factory, default_tenant_row, tokens=100)
    await _seed_usage(session_factory, other_tenant, tokens=200)

    r = await client.get(
        f"/api/platform/usage/timeseries?days=7&tenant_id={other_tenant}", headers=staff_headers
    )
    assert r.status_code == 200
    points = r.json()
    assert len(points) == 1
    assert points[0]["total_tokens"] == 200
    assert points[0]["request_count"] == 1
