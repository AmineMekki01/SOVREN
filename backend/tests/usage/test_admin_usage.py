"""Tests for admin usage API."""

import pytest
from sqlalchemy import select

from app.models import TokenUsage
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_usage_summary_admin_only(client, auth_headers):
    res = await client.get("/api/admin/usage/summary", headers=auth_headers)
    assert res.status_code == 403


async def test_usage_summary_empty(client, admin_headers):
    res = await client.get("/api/admin/usage/summary", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total_requests"] == 0
    # Tenant-facing summary deliberately omits tokens/cost -- tenants are
    # billed a flat platform+seat price, not per-token; see usage.py.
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
    assert data["by_agent"] == [{"agent_slug": "hr", "requests": 3}]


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
