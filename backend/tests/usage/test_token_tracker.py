"""Tests for token_tracker service."""

import uuid

import pytest
from sqlalchemy import select

from app.models import TokenUsage
from app.domains.usage.services.token_tracker import record_usage

pytestmark = pytest.mark.asyncio


async def test_record_usage_perspects(session_factory, monkeypatch):
    async with session_factory() as session:
        from app.models.user import User
        from app.core.security import hash_password
        user = User(email="track@example.com", password_hash=hash_password("x"))
        session.add(user)
        await session.commit()
        await session.refresh(user)

    monkeypatch.setattr("app.domains.usage.services.token_tracker.async_session_factory", session_factory)
    await record_usage(user.id, "hr", "gpt-5.6-luna", 100, 50)

    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        records = rows.all()
        assert len(records) == 1
        assert records[0].input_tokens == 100
        assert records[0].output_tokens == 50
        assert records[0].total_tokens == 150


async def test_record_usage_skips_none_user(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.async_session_factory", session_factory)
    await record_usage(None, "hr", "glm-5.2", 100, 50)
    async with session_factory() as session:
        rows = await session.scalars(select(TokenUsage))
        assert len(rows.all()) == 0


async def test_record_usage_skips_zero_tokens(session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.async_session_factory", session_factory)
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

    monkeypatch.setattr("app.domains.usage.services.token_tracker.async_session_factory", session_factory)
    await record_usage(user.id, "hr", "gpt-5.6-luna", 1000, 500)

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage))
        assert row is not None
        assert row.estimated_cost_usd > 0
