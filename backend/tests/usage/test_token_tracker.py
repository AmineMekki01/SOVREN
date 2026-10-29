"""Tests for token_tracker service."""

import uuid

import pytest
from sqlalchemy import select

from app.models import TokenUsage
from app.domains.usage.services.token_tracker import record_tool_usage, record_usage

pytestmark = pytest.mark.asyncio


async def test_record_usage_perspects(session_factory, monkeypatch):
    async with session_factory() as session:
        from app.models.user import User
        from app.core.security import hash_password
        user = User(email="track@example.com", password_hash=hash_password("x"))
        session.add(user)
        await session.commit()
        await session.refresh(user)

    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(user.id, "hr", "gpt-5.6-luna", 100, 50)

    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        records = rows.all()
        assert len(records) == 1
        assert records[0].input_tokens == 100
        assert records[0].output_tokens == 50
        assert records[0].total_tokens == 150


async def test_record_usage_keeps_service_actor_calls_without_a_user(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(None, "hr", "glm-5.2", 100, 50, operation="evaluation_generation")
    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.user_id is None
        assert row.actor_type == "system"
        assert row.operation == "evaluation_generation"
        assert row.billing_class == "managed"
        assert row.cost_status == "priced"


async def test_record_usage_skips_zero_tokens(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(uuid.uuid4(), "hr", "glm-5.2", 0, 0)
    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        assert len(rows.all()) == 0


async def test_record_usage_calculates_cost(session_factory, monkeypatch):
    async with session_factory() as session:
        from app.models.user import User
        from app.core.security import hash_password
        user = User(email="cost@example.com", password_hash=hash_password("x"))
        session.add(user)
        await session.commit()
        await session.refresh(user)

    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(user.id, "hr", "gpt-5.6-luna", 1000, 500)

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.estimated_cost_usd > 0


async def test_record_usage_snapshots_provider_and_execution_identity(session_factory, monkeypatch):
    from app.core.config import settings
    from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
    from app.core.pricing import COST_MARKUP, pricing_table_version
    from app.core.security import hash_password
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.models import Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="metered-tenant", name="Metered Tenant"))
        user = User(
            email="metered@example.com",
            password_hash=hash_password("x"),
            tenant_id=tenant_id,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    tenant_token = set_current_tenant(tenant_id)
    message_id = uuid.uuid4()
    context_token = set_execution_context(ExecutionContext(
        tenant_id=str(tenant_id),
        actor_type="api_key",
        actor_id="key-123",
        user_id=str(user.id),
        agent_slug="hr",
        channel="api",
        message_id=str(message_id),
        run_id="run-123",
    ))
    try:
        await record_usage(user.id, "hr", "gpt-5.6-luna", 1000, 500, operation="agent_completion")
    finally:
        reset_execution_context(context_token)
        reset_current_tenant(tenant_token)

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.tenant_id == tenant_id
        assert row.user_id == user.id
        assert row.actor_type == "api_key"
        assert row.actor_id == "key-123"
        assert row.agent_slug == "hr"
        assert row.channel == "api"
        assert row.run_id == "run-123"
        assert row.message_id == message_id
        assert row.operation == "agent_completion"
        assert row.provider == "openai"
        assert row.billing_class == "managed"
        assert row.cost_status == "priced"
        assert row.pricing_version == pricing_table_version()
        assert row.usd_to_eur_rate_snapshot == settings.usd_to_eur_rate
        assert row.billing_markup_snapshot == COST_MARKUP
        assert row.provider_cost_eur == row.estimated_cost_usd * settings.usd_to_eur_rate
        assert row.billed_cost_eur == row.provider_cost_eur * COST_MARKUP


async def test_record_usage_publishes_the_committed_cost_to_the_trace(session_factory, monkeypatch):
    from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
    from app.core.security import hash_password
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.models import Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    emitted = []
    monkeypatch.setattr(
        "app.core.tracing.record_cost_step",
        lambda trace_id, step: emitted.append((trace_id, step)),
    )

    tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="trace-tenant", name="Trace Tenant"))
        user = User(email="trace@example.com", password_hash=hash_password("x"), tenant_id=tenant_id)
        session.add(user)
        await session.commit()
        await session.refresh(user)

    ctx = ExecutionContext(tenant_id=str(tenant_id), user_id=str(user.id), trace_id="trace-42")
    tenant_token = set_current_tenant(tenant_id)
    context_token = set_execution_context(ctx)
    try:
        await record_usage(user.id, "hr", "gpt-5.6-luna", 1000, 500, operation="agent_completion")
    finally:
        reset_execution_context(context_token)
        reset_current_tenant(tenant_token)

    assert len(emitted) == 1
    trace_id, step = emitted[0]
    assert trace_id == "trace-42"
    assert step["operation"] == "agent_completion"
    assert step["model"] == "gpt-5.6-luna"
    assert step["input_tokens"] == 1000
    assert step["output_tokens"] == 500
    assert step["cost_status"] == "priced"
    assert step["provider_cost_eur"] > 0
    assert step["billed_cost_eur"] > step["provider_cost_eur"]
    assert ctx.usage.cost_records == [step]


async def test_record_tool_usage_charges_the_configured_flat_cost(session_factory, monkeypatch):
    async with session_factory() as session:
        from app.models.user import User
        from app.core.security import hash_password
        user = User(email="tool@example.com", password_hash=hash_password("x"))
        session.add(user)
        await session.commit()
        await session.refresh(user)

    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_tool_usage(user.id, "hr", "web_search")

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.model == "web_search"
        assert row.estimated_cost_usd == 0.005
        assert row.billed_cost_eur > 0
        assert row.provider == "linkup"
        assert row.operation == "web_search"
        assert row.resource_units == 1
        assert row.resource_unit == "request"
        assert row.total_tokens == 0


async def test_record_tool_usage_marks_unknown_tool_prices_unpriced(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_tool_usage(None, "hr", "unknown_provider_tool")
    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.estimated_cost_usd is None
        assert row.billing_class == "unpriced"
        assert row.cost_status == "unpriced"
        assert row.operation == "unknown_provider_tool"


async def test_record_usage_persists_with_the_current_tenant_when_context_is_set(session_factory, monkeypatch):
    """record_usage previously opened a raw async_session_factory() session,
    bypassing tenant_scoped_session() entirely -- on real Postgres RLS that
    means the insert's WITH CHECK never has app.tenant_id set, so it fails
    silently (record_usage swallows all exceptions by design). This exercises
    the real tenant_scoped_session() path (not a full bypass patch like the
    tests above) so the auto-stamp behavior it depends on is actually tested.
    """
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.core.security import hash_password
    from app.db import session as db_session
    from app.models import Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tid, slug="usage-tenant", name="Usage Tenant"))
        user = User(email="usage-scoped@example.com", password_hash=hash_password("x"), tenant_id=tid)
        session.add(user)
        await session.commit()
        await session.refresh(user)

    token = set_current_tenant(tid)
    try:
        await record_usage(user.id, "hr", "gpt-5.6-luna", 100, 50)
    finally:
        reset_current_tenant(token)

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.tenant_id == tid


async def test_record_usage_is_silently_dropped_without_tenant_context(session_factory, monkeypatch):
    """Pins the bug itself: with no tenant in context, the insert violates
    TokenUsage.tenant_id's NOT NULL constraint and record_usage's blanket
    except swallows it -- exactly the "usage silently reports zero" failure
    mode from the audit, reproduced without mocking away tenant_scoped_session.
    """
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.core.security import hash_password
    from app.db import session as db_session
    from app.models import Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tid, slug="usage-tenant2", name="Usage Tenant 2"))
        user = User(email="usage-unscoped@example.com", password_hash=hash_password("x"), tenant_id=tid)
        session.add(user)
        await session.commit()
        await session.refresh(user)

    no_tenant_token = set_current_tenant(None)
    try:
        await record_usage(user.id, "hr", "gpt-5.6-luna", 100, 50)
    finally:
        reset_current_tenant(no_tenant_token)

    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        assert len(rows.all()) == 0
