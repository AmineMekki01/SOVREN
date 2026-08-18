"""Tests for admin usage API."""

import pytest
from sqlalchemy import select

from app.models import TokenUsage
from app.models.user import User

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def default_tenant_row(session_factory):
    from tests.conftest import DEFAULT_TEST_TENANT
    from app.models import Tenant

    async with session_factory() as session:
        session.add(Tenant(id=DEFAULT_TEST_TENANT, slug="default-test", name="Default Test Co"))
        await session.commit()
    return DEFAULT_TEST_TENANT


async def test_usage_summary_admin_only(client, auth_headers):
    res = await client.get("/api/admin/usage/summary", headers=auth_headers)
    assert res.status_code == 403


async def test_usage_summary_empty(client, admin_headers):
    res = await client.get("/api/admin/usage/summary", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 0
    # Raw token counts and USD cost stay internal -- tenants see credits
    # (credits_used/credits_included/used_pct), not tokens or dollars.
    assert "total_tokens" not in data
    assert "total_cost_usd" not in data


async def test_usage_summary_with_data(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        for i in range(3):
            session.add(TokenUsage(
                user_id=admin.id,
                agent_slug="hr",
                model="gpt-5.4-nano",
                input_tokens=100,
                output_tokens=50,
                total_tokens=150,
                estimated_cost_usd=0.001,
            ))
        await session.commit()
    res = await client.get("/api/admin/usage/summary", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 3
    assert data["by_agent"] == [{"agent_slug": "hr", "requests": 3, "credits": 1}]


async def test_usage_summary_breakdown_rows_include_credits(client, admin_headers, session_factory):
    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, credits_to_eur

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id,
            agent_slug="hr",
            model="gpt-5.4-nano",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=credits_to_eur(40) / settings.usd_to_eur_rate / COST_MARKUP,
        ))
        await session.commit()
    res = await client.get("/api/admin/usage/summary", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["by_agent"][0]["credits"] == 40
    assert data["by_user"][0]["credits"] == 40
    assert data["by_model"][0]["credits"] == 40


async def test_usage_summary_date_filter(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id,
            agent_slug="hr",
            model="gpt-5.4-nano",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=0.001,
        ))
        await session.commit()
    res = await client.get(
        "/api/admin/usage/summary?start_date=2000-01-01T00:00:00&end_date=2000-12-31T00:00:00",
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["total_requests"] == 0


async def test_usage_timeseries(client, admin_headers):
    res = await client.get("/api/admin/usage/timeseries?days=7", headers=admin_headers)
    assert res.status_code == 200
    assert isinstance(res.json(), list)


async def test_usage_timeseries_agent_filter(client, admin_headers):
    res = await client.get("/api/admin/usage/timeseries?days=7&agent_slug=hr", headers=admin_headers)
    assert res.status_code == 200
    assert isinstance(res.json(), list)


async def test_usage_timeseries_includes_credits(client, admin_headers, session_factory):
    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, credits_to_eur

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id,
            agent_slug="hr",
            model="gpt-5.4-nano",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=credits_to_eur(60) / settings.usd_to_eur_rate / COST_MARKUP,
        ))
        await session.commit()

    res = await client.get("/api/admin/usage/timeseries?days=7", headers=admin_headers)
    assert res.status_code == 200
    points = res.json()
    assert len(points) == 1
    assert points[0]["credits"] == 60


async def test_recent_usage(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id,
            agent_slug="hr",
            model="gpt-5.4-nano",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=0.001,
        ))
        await session.commit()
    res = await client.get("/api/admin/usage/recent", headers=admin_headers)
    assert res.status_code == 200
    assert len(res.json()) == 1


async def test_recent_usage_pagination(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        for i in range(5):
            session.add(TokenUsage(
                user_id=admin.id,
                agent_slug="hr",
                model="gpt-5.4-nano",
                input_tokens=100,
                output_tokens=50,
                total_tokens=150,
                estimated_cost_usd=0.001,
            ))
        await session.commit()
    res = await client.get("/api/admin/usage/recent?limit=2&offset=0", headers=admin_headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_recent_usage_groups_calls_from_the_same_conversation(client, admin_headers, session_factory):
    """A workflow turn can trigger many real LLM calls (retrieve, reflect,
    multi-step reasoning) -- listing each one as its own row reads as a bug
    ("why was this called 11 times?") rather than the one real conversation
    it was. They must collapse into a single row with an accurate count."""
    from app.models import Conversation

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        convo = Conversation(user_id=admin.id, title="offboarding")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        for cost in (0.001, 0.002, 0.0015):
            session.add(TokenUsage(
                user_id=admin.id, agent_slug="hr", model="gpt-5.6-luna",
                conversation_id=convo.id,
                input_tokens=100, output_tokens=50, total_tokens=150,
                estimated_cost_usd=cost,
            ))
        await session.commit()

    res = await client.get("/api/admin/usage/recent", headers=admin_headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["call_count"] == 3
    assert items[0]["model"] == "gpt-5.6-luna"
    assert items[0]["credits"] > 0


async def test_recent_usage_shows_distinct_model_count_when_a_conversation_used_more_than_one(
    client, admin_headers, session_factory,
):
    from app.models import Conversation

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        convo = Conversation(user_id=admin.id, title="mixed models")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        for model in ("gpt-5.6-luna", "mistral-large-2512"):
            session.add(TokenUsage(
                user_id=admin.id, agent_slug="hr", model=model,
                conversation_id=convo.id,
                input_tokens=100, output_tokens=50, total_tokens=150,
                estimated_cost_usd=0.001,
            ))
        await session.commit()

    res = await client.get("/api/admin/usage/recent", headers=admin_headers)
    items = res.json()
    assert len(items) == 1
    assert items[0]["model"] == "2 models"


async def test_recent_usage_calls_without_a_conversation_do_not_collapse_together(
    client, admin_headers, session_factory,
):
    """Two unrelated calls with no conversation_id must stay two separate
    rows -- grouping by a shared NULL would wrongly merge them."""
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        for _ in range(2):
            session.add(TokenUsage(
                user_id=admin.id, agent_slug="hr", model="gpt-5.6-luna",
                conversation_id=None,
                input_tokens=100, output_tokens=50, total_tokens=150,
                estimated_cost_usd=0.001,
            ))
        await session.commit()

    res = await client.get("/api/admin/usage/recent", headers=admin_headers)
    items = res.json()
    assert len(items) == 2
    assert all(item["call_count"] == 1 for item in items)


async def test_recent_usage_filters_by_agent_slug(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id, agent_slug="hr", model="gpt-5.4-nano",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        session.add(TokenUsage(
            user_id=admin.id, agent_slug="finance", model="gpt-5.4-nano",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        await session.commit()

    res = await client.get("/api/admin/usage/recent?agent_slug=hr", headers=admin_headers)
    items = res.json()
    assert len(items) == 1
    assert items[0]["agent_slug"] == "hr"


async def test_recent_usage_filters_by_user_id(client, admin_headers, session_factory):
    from app.core.security import hash_password
    from app.models.user import UserRole

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        other = User(email="other@example.com", password_hash=hash_password("password123"), role=UserRole.USER)
        session.add(other)
        await session.flush()
        session.add(TokenUsage(
            user_id=admin.id, agent_slug="hr", model="gpt-5.4-nano",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        session.add(TokenUsage(
            user_id=other.id, agent_slug="hr", model="gpt-5.4-nano",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        await session.commit()
        other_id = other.id

    res = await client.get(f"/api/admin/usage/recent?user_id={other_id}", headers=admin_headers)
    items = res.json()
    assert len(items) == 1
    assert items[0]["user_email"] == "other@example.com"


async def test_recent_usage_filters_by_model(client, admin_headers, session_factory):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(TokenUsage(
            user_id=admin.id, agent_slug="hr", model="gpt-5.4-nano",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        session.add(TokenUsage(
            user_id=admin.id, agent_slug="hr", model="mistral-large-2512",
            input_tokens=100, output_tokens=50, total_tokens=150, estimated_cost_usd=0.001,
        ))
        await session.commit()

    res = await client.get("/api/admin/usage/recent?model=mistral-large-2512", headers=admin_headers)
    items = res.json()
    assert len(items) == 1
    assert items[0]["model"] == "mistral-large-2512"


async def test_usage_summary_includes_credit_plan_fields(client, ai_admin_headers, session_factory, default_tenant_row):
    from app.models import TenantCreditPlan
    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, credits_to_eur
    from app.models import TokenUsage
    import uuid as uuid_mod

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=1000))
        session.add(TokenUsage(
            tenant_id=default_tenant_row, user_id=uuid_mod.uuid4(), agent_slug="hr", model="m",
            input_tokens=1, output_tokens=1, total_tokens=2,
            estimated_cost_usd=credits_to_eur(250) / settings.usd_to_eur_rate / COST_MARKUP,
        ))
        await session.commit()

    res = await client.get("/api/admin/usage/summary", headers=ai_admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["credits_included"] == 1000
    assert body["credits_used"] == 250
    assert body["used_pct"] == 25.0
    assert body["overage_enabled"] is False


async def test_usage_summary_shows_100_percent_when_monthly_credits_is_explicitly_zero(
    client, ai_admin_headers, session_factory, default_tenant_row
):
    """A plan with monthly_credits=0 is an explicit zero allotment
    (exhausted), not "no plan configured" (which shows 0%)."""
    from app.models import TenantCreditPlan

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=0))
        await session.commit()

    res = await client.get("/api/admin/usage/summary", headers=ai_admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["credits_included"] == 0
    assert body["used_pct"] == 100.0


async def test_update_credit_plan(client, ai_admin_headers, default_tenant_row):
    res = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": 5000, "alert_threshold_pct": 90, "overage_enabled": True},
    )
    assert res.status_code == 200

    res2 = await client.get("/api/admin/usage/credit-plan", headers=ai_admin_headers)
    body = res2.json()
    assert body["monthly_credits"] == 5000
    assert body["alert_threshold_pct"] == 90
    assert body["overage_enabled"] is True


async def test_update_credit_plan_rejects_negative_monthly_credits(client, ai_admin_headers):
    res = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": -1, "alert_threshold_pct": 80},
    )
    assert res.status_code == 422


async def test_update_credit_plan_accepts_zero_monthly_credits_as_a_hard_block(client, ai_admin_headers):
    res = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": 0, "alert_threshold_pct": 80},
    )
    assert res.status_code == 200


async def test_update_credit_plan_rejects_alert_threshold_out_of_range(client, ai_admin_headers):
    too_high = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": 1000, "alert_threshold_pct": 500},
    )
    assert too_high.status_code == 422

    zero = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": 1000, "alert_threshold_pct": 0},
    )
    assert zero.status_code == 422
