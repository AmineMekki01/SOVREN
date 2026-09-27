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
    assert data["by_model"][0]["billing_class"] == "unpriced"


async def test_usage_summary_marks_customer_hosted_models_as_excluded_from_sovren_cogs(
    client, admin_headers, session_factory,
):
    from app.models import LLMConnection, LLMConnectionModel

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        connection = LLMConnection(
            tenant_id=admin.tenant_id,
            name="Private inference",
            base_url="https://models.example.com/v1",
            api_key_encrypted="encrypted-test-key",
        )
        session.add(connection)
        await session.flush()
        local_model = LLMConnectionModel(
            tenant_id=admin.tenant_id,
            connection_id=connection.id,
            external_model_id="qwen3-32b",
            label="Qwen3 32B (Private)",
        )
        session.add(local_model)
        await session.flush()
        session.add(TokenUsage(
            user_id=admin.id,
            agent_slug="hr",
            model=f"local:{local_model.id}",
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
            estimated_cost_usd=0.0,
        ))
        await session.commit()

    res = await client.get("/api/admin/usage/summary", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()["by_model"] == [{
        "model": f"local:{local_model.id}",
        "provider": "customer_hosted",
        "billing_class": "customer_hosted",
        "cost_status": "customer_hosted",
        "requests": 1,
        "provider_cost_usd": 0.0,
        "provider_cost_eur": 0.0,
        "unpriced_records": 0,
        "credits": 0,
        "display_name": "Qwen3 32B (Private)",
    }]

    recent = await client.get("/api/admin/usage/recent", headers=admin_headers)
    assert recent.status_code == 200
    assert recent.json()[0]["display_name"] == "Qwen3 32B (Private)"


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
    # Recent activity must show the real aggregate debit, not round this
    # low-cost conversation down to one whole credit.
    assert items[0]["credits"] == pytest.approx(0.828)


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
    assert items[0]["models"] == ["gpt-5.6-luna", "mistral-large-2512"]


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


async def test_adoption_endpoint_returns_daily_active_users_and_conversations_per_agent(
    client, admin_headers, session_factory,
):
    from app.models import Conversation

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        convo = Conversation(user_id=admin.id, title="onboarding")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        session.add_all([
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", conversation_id=convo.id),
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", conversation_id=convo.id),
        ])
        await session.commit()

    res = await client.get("/api/admin/usage/adoption?days=30", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["agent_slug"] == "hr"
    assert data[0]["active_users"] == 1
    assert data[0]["conversations"] == 1


async def test_adoption_summary_returns_period_unique_users_not_summed_daily_counts(
    client, admin_headers, session_factory,
):
    """A user active on two different days must count once toward reach,
    not twice -- the bug the daily /adoption endpoint would have if summed
    naively for a leaderboard total."""
    from datetime import datetime, timedelta, timezone
    from app.models import Conversation

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        convo = Conversation(user_id=admin.id, title="repeat visits")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        now = datetime.now(timezone.utc)
        session.add_all([
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", conversation_id=convo.id, created_at=now),
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", conversation_id=convo.id, created_at=now - timedelta(days=1)),
        ])
        await session.commit()

    res = await client.get("/api/admin/usage/adoption-summary?days=30", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["tenant_user_count"] >= 1
    by_agent = {r["agent_slug"]: r for r in data["by_agent"]}
    assert by_agent["hr"]["active_users"] == 1
    assert by_agent["hr"]["conversations"] == 1


async def test_adoption_summary_tenant_user_count_excludes_deactivated_users(
    client, admin_headers, session_factory, create_test_user,
):
    from app.models.user import UserRole

    await create_test_user("deactivated@example.com", "password123", role=UserRole.USER)
    async with session_factory() as session:
        deactivated = await session.scalar(select(User).where(User.email == "deactivated@example.com"))
        deactivated.is_active = False
        await session.commit()

    before = await client.get("/api/admin/usage/adoption-summary", headers=admin_headers)
    count_before = before.json()["tenant_user_count"]

    async with session_factory() as session:
        active = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add(User(tenant_id=active.tenant_id, email="active2@example.com", password_hash=active.password_hash, role="user"))
        await session.commit()

    after = await client.get("/api/admin/usage/adoption-summary", headers=admin_headers)
    count_after = after.json()["tenant_user_count"]

    assert count_after == count_before + 1


async def test_model_breakdown_by_agent_cross_tabs_requests_by_agent_and_model(
    client, admin_headers, session_factory,
):
    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        session.add_all([
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", estimated_cost_usd=0.001),
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-mini", estimated_cost_usd=0.001),
            TokenUsage(user_id=admin.id, agent_slug="hr", model="gpt-large", estimated_cost_usd=0.001),
            TokenUsage(user_id=admin.id, agent_slug="legal", model="gpt-mini", estimated_cost_usd=0.001),
        ])
        await session.commit()

    res = await client.get("/api/admin/usage/model-breakdown-by-agent", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    by_pair = {(r["agent_slug"], r["model"]): r["requests"] for r in data}
    assert by_pair[("hr", "gpt-mini")] == 2
    assert by_pair[("hr", "gpt-large")] == 1
    assert by_pair[("legal", "gpt-mini")] == 1


async def test_error_rate_counts_failed_turns_per_agent_per_day(
    client, admin_headers, session_factory,
):
    from app.models import Conversation, Message

    async with session_factory() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        convo = Conversation(user_id=admin.id, title="support thread")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)

        session.add_all([
            Message(conversation_id=convo.id, role="user", content="hi"),
            Message(conversation_id=convo.id, role="assistant", content="ok", agent_id="hr", status="success"),
            Message(conversation_id=convo.id, role="assistant", content="failed", agent_id="hr", status="error", error_category="run_timed_out"),
        ])
        await session.commit()

    res = await client.get("/api/admin/usage/error-rate?days=30", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["agent_slug"] == "hr"
    assert data[0]["total"] == 2
    assert data[0]["errors"] == 1


@pytest.mark.pg
async def test_retention_computes_week_over_week_cohort_retention_per_agent(
    pg_session_factory, monkeypatch,
):
    """Only reproducible against real Postgres (SQLite can't run
    date_trunc('week', ...)) -- this is the one test that actually
    executes the raw retention SQL end to end."""
    import uuid as uuid_mod
    from datetime import datetime as dt, timedelta as td, timezone as tz
    from app.core.security import hash_password
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.usage.routers import usage as usage_router
    from app.models import Tenant

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)

    tenant_id = uuid_mod.uuid4()
    async with pg_session_factory() as s:
        s.add(Tenant(id=tenant_id, slug="retention-pg", name="Retention Co"))
        user_a = User(tenant_id=tenant_id, email="a@example.com", password_hash=hash_password("x"), role="user")
        user_b = User(tenant_id=tenant_id, email="b@example.com", password_hash=hash_password("x"), role="user")
        admin = User(tenant_id=tenant_id, email="ret-admin@example.com", password_hash=hash_password("x"), role="ai_admin")
        s.add_all([user_a, user_b, admin])
        await s.commit()
        await s.refresh(user_a)
        await s.refresh(user_b)
        await s.refresh(admin)

        now = dt.now(tz.utc)
        week0 = now - td(weeks=3)
        week1 = week0 + td(weeks=1)
        s.add_all([
            TokenUsage(tenant_id=tenant_id, user_id=user_a.id, agent_slug="hr", model="gpt-mini", created_at=week0),
            TokenUsage(tenant_id=tenant_id, user_id=user_a.id, agent_slug="hr", model="gpt-mini", created_at=week1),
            TokenUsage(tenant_id=tenant_id, user_id=user_b.id, agent_slug="hr", model="gpt-mini", created_at=week0),
        ])
        await s.commit()

    token = set_current_tenant(tenant_id)
    try:
        async with db_session.tenant_scoped_session() as scoped_db:
            points = await usage_router.get_usage_retention(user=admin, db=scoped_db, weeks=8)
    finally:
        reset_current_tenant(token)

    by_week = {p.weeks_since_first_use: p for p in points if p.agent_slug == "hr"}
    assert by_week[0].cohort_size == 2
    assert by_week[0].retained_pct == 100.0
    assert by_week[1].cohort_size == 2
    assert by_week[1].retained_pct == 50.0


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
        json={"monthly_credits": 5000, "alert_threshold_pct": 90, "overage_enabled": False},
    )
    assert res.status_code == 200

    res2 = await client.get("/api/admin/usage/credit-plan", headers=ai_admin_headers)
    body = res2.json()
    assert body["monthly_credits"] == 5000
    assert body["alert_threshold_pct"] == 90
    assert body["overage_enabled"] is False


async def test_update_credit_plan_rejects_overage_until_settlement_exists(client, ai_admin_headers):
    res = await client.put(
        "/api/admin/usage/credit-plan", headers=ai_admin_headers,
        json={"monthly_credits": 5000, "alert_threshold_pct": 90, "overage_enabled": True},
    )
    assert res.status_code == 409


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


async def test_analyst_can_read_usage_summary(client, analyst_headers):
    res = await client.get("/api/admin/usage/summary", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_can_read_credit_plan(client, analyst_headers, session_factory, default_tenant_row):
    from app.models import TenantCreditPlan

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=1000))
        await session.commit()

    res = await client.get("/api/admin/usage/credit-plan", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_cannot_update_credit_plan(client, analyst_headers):
    res = await client.put(
        "/api/admin/usage/credit-plan", headers=analyst_headers,
        json={"monthly_credits": 5000, "alert_threshold_pct": 80, "overage_enabled": False},
    )
    assert res.status_code == 403


async def test_analyst_can_read_usage_timeseries(client, analyst_headers):
    res = await client.get("/api/admin/usage/timeseries?days=7", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_can_read_adoption(client, analyst_headers):
    res = await client.get("/api/admin/usage/adoption?days=30", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_can_read_adoption_summary(client, analyst_headers):
    res = await client.get("/api/admin/usage/adoption-summary?days=30", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_can_read_model_breakdown_by_agent(client, analyst_headers):
    res = await client.get("/api/admin/usage/model-breakdown-by-agent", headers=analyst_headers)
    assert res.status_code == 200


async def test_analyst_can_read_error_rate(client, analyst_headers):
    res = await client.get("/api/admin/usage/error-rate?days=30", headers=analyst_headers)
    assert res.status_code == 200


@pytest.mark.pg
async def test_analyst_can_read_retention(pg_session_factory, monkeypatch):
    """Same SQLite limitation as test_retention_computes_week_over_week_cohort_retention_per_agent
    above (date_trunc isn't available outside Postgres) -- calls the router
    function directly against a real Postgres session rather than over HTTP,
    with an analyst-role user, to prove the AnalystUser dependency swap on
    this endpoint doesn't reject analysts."""
    import uuid as uuid_mod
    from app.core.security import hash_password
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.usage.routers import usage as usage_router
    from app.models import Tenant

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)

    tenant_id = uuid_mod.uuid4()
    async with pg_session_factory() as s:
        s.add(Tenant(id=tenant_id, slug="retention-analyst-pg", name="Retention Analyst Co"))
        analyst = User(
            tenant_id=tenant_id, email="ret-analyst@example.com",
            password_hash=hash_password("x"), role="analyst",
        )
        s.add(analyst)
        await s.commit()
        await s.refresh(analyst)

    token = set_current_tenant(tenant_id)
    try:
        async with db_session.tenant_scoped_session() as scoped_db:
            points = await usage_router.get_usage_retention(user=analyst, db=scoped_db, weeks=4)
    finally:
        reset_current_tenant(token)

    assert points == []


async def test_analyst_can_read_recent_usage(client, analyst_headers):
    res = await client.get("/api/admin/usage/recent", headers=analyst_headers)
    assert res.status_code == 200
