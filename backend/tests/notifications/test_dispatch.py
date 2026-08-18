import uuid

import pytest

from app.domains.notifications.services import dispatch
from app.models import Notification, Tenant, User, UserRole

pytestmark = pytest.mark.asyncio


async def _make_tenant_with_users(session_factory, slug: str):
    async with session_factory() as session:
        tenant = Tenant(slug=slug, name=slug)
        session.add(tenant)
        await session.flush()
        admin = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email=f"admin@{slug}.example",
            password_hash="x", role=UserRole.ADMIN,
        )
        member = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email=f"member@{slug}.example",
            password_hash="x", role=UserRole.USER,
        )
        inactive = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email=f"inactive@{slug}.example",
            password_hash="x", role=UserRole.USER, is_active=False,
        )
        session.add_all([admin, member, inactive])
        await session.commit()
        return tenant.id, admin, member, inactive


async def test_notify_tenant_admins_creates_admin_category_rows_for_admins_only(session_factory, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    tenant_id, admin, member, inactive = await _make_tenant_with_users(session_factory, "dispatch-admins")

    recipients = await dispatch.notify_tenant_admins(
        tenant_id, type="credit_threshold", title="80% used", body="body",
    )

    assert [r.id for r in recipients] == [admin.id]

    from sqlalchemy import select
    async with session_factory() as session:
        rows = (await session.scalars(select(Notification).where(Notification.tenant_id == tenant_id))).all()
    assert len(rows) == 1
    assert rows[0].user_id == admin.id
    assert rows[0].category == "admin"


async def test_notify_tenant_users_creates_user_category_rows_for_active_users_only(session_factory, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    tenant_id, admin, member, inactive = await _make_tenant_with_users(session_factory, "dispatch-users")

    recipients = await dispatch.notify_tenant_users(
        tenant_id, type="announcement", title="New agent", body="body",
    )

    assert {r.id for r in recipients} == {admin.id, member.id}

    from sqlalchemy import select
    async with session_factory() as session:
        rows = (await session.scalars(select(Notification).where(Notification.tenant_id == tenant_id))).all()
    assert len(rows) == 2
    assert all(r.category == "user" for r in rows)
    assert {r.user_id for r in rows} == {admin.id, member.id}


async def test_notify_tenant_users_with_no_active_users_creates_nothing(session_factory, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    async with session_factory() as session:
        tenant = Tenant(slug="dispatch-empty", name="dispatch-empty")
        session.add(tenant)
        await session.commit()
        tenant_id = tenant.id

    recipients = await dispatch.notify_tenant_users(tenant_id, type="announcement", title="t", body="b")

    assert recipients == []


async def test_notify_tenant_users_stamps_agent_slug_when_given(session_factory, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    tenant_id, admin, member, inactive = await _make_tenant_with_users(session_factory, "dispatch-agent-slug")

    await dispatch.notify_tenant_users(
        tenant_id, type="announcement", title="New agent", body="body", agent_slug="legal_contract",
    )

    from sqlalchemy import select
    async with session_factory() as session:
        rows = (await session.scalars(select(Notification).where(Notification.tenant_id == tenant_id))).all()
    assert all(r.agent_slug == "legal_contract" for r in rows)


async def test_notify_tenant_users_agent_slug_defaults_to_none(session_factory, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    tenant_id, admin, member, inactive = await _make_tenant_with_users(session_factory, "dispatch-agent-slug-2")

    await dispatch.notify_tenant_users(tenant_id, type="announcement", title="t", body="b")

    from sqlalchemy import select
    async with session_factory() as session:
        rows = (await session.scalars(select(Notification).where(Notification.tenant_id == tenant_id))).all()
    assert all(r.agent_slug is None for r in rows)
