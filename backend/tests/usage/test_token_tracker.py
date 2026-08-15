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


async def test_record_usage_skips_none_user(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(None, "hr", "glm-5.2", 100, 50)
    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        assert len(rows.all()) == 0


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
        assert row.estimated_cost_usd == 0.006
        assert row.total_tokens == 0


async def test_record_tool_usage_is_a_noop_for_unpriced_tools(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_tool_usage(uuid.uuid4(), "hr", "retrieve")
    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        assert len(rows.all()) == 0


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
