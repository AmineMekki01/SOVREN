"""Tests for admin users API."""

import pytest

from app.models.user import UserRole

pytestmark = pytest.mark.asyncio


async def test_list_users_admin_only(client, auth_headers):
    res = await client.get("/api/admin/users", headers=auth_headers)
    assert res.status_code == 403


async def test_list_users(client, admin_headers, create_test_user):
    await create_test_user("user1@example.com", "pass")
    await create_test_user("user2@example.com", "pass")
    res = await client.get("/api/admin/users", headers=admin_headers)
    assert res.status_code == 200
    users = res.json()
    emails = [u["email"] for u in users]
    assert "user1@example.com" in emails
    assert "user2@example.com" in emails
    assert "admin@example.com" in emails


async def test_list_users_includes_roles(client, admin_headers):
    res = await client.get("/api/admin/users", headers=admin_headers)
    assert res.status_code == 200
    for u in res.json():
        assert "role" in u


async def test_invite_user_requires_admin(client, auth_headers):
    res = await client.post(
        "/api/admin/users/invite", headers=auth_headers,
        json={"email": "new@example.com", "role": "user"},
    )
    assert res.status_code == 403


async def test_invite_user_is_rate_limited(client, admin_headers, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_actions", "2/minute")

    for i in range(2):
        res = await client.post(
            "/api/admin/users/invite", headers=admin_headers,
            json={"email": f"ratelimit{i}@example.com", "role": "user"},
        )
        assert res.status_code != 429

    res = await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "ratelimit-over@example.com", "role": "user"},
    )
    assert res.status_code == 429


async def test_invite_user_creates_a_pending_inactive_user(
    client, admin_headers, session_factory, monkeypatch
):
    from app.models.user import User
    from sqlalchemy import select

    sent = {}

    async def fake_send_user_invite(**kwargs):
        sent.update(kwargs)
        return True

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", fake_send_user_invite)

    res = await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "new-teammate@example.com", "role": "user"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["email"] == "new-teammate@example.com"
    assert body["is_active"] is False

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "new-teammate@example.com"))
        assert row is not None
        assert row.is_active is False
        assert row.role == "user"

    assert sent["to_email"] == "new-teammate@example.com"
    assert "invite_url" in sent


async def test_invite_user_rejects_an_already_registered_email(client, admin_headers):
    res = await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "admin@example.com", "role": "user"},
    )
    assert res.status_code == 409


async def test_invite_user_is_audited(client, admin_headers, session_factory, monkeypatch):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())

    await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "audited-invite@example.com", "role": "user"},
    )

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "user.invite")
        )
        assert entry is not None
        assert entry.target_id == "audited-invite@example.com"


async def _true():
    return True


async def test_update_user_role(client, admin_headers, create_test_user):
    user = await create_test_user("teammate@example.com", "pass123")
    res = await client.patch(
        f"/api/admin/users/{user.id}", headers=admin_headers, json={"role": "admin"},
    )
    assert res.status_code == 200
    assert res.json()["role"] == "admin"


async def test_update_user_deactivate(client, admin_headers, create_test_user):
    user = await create_test_user("teammate2@example.com", "pass123")
    res = await client.patch(
        f"/api/admin/users/{user.id}", headers=admin_headers, json={"is_active": False},
    )
    assert res.status_code == 200
    assert res.json()["is_active"] is False


async def test_update_user_cannot_deactivate_self(client, admin_headers):
    from sqlalchemy import select
    from app.models.user import User

    res_list = await client.get("/api/admin/users", headers=admin_headers)
    self_id = next(u["id"] for u in res_list.json() if u["email"] == "admin@example.com")

    res = await client.patch(
        f"/api/admin/users/{self_id}", headers=admin_headers, json={"is_active": False},
    )
    assert res.status_code == 400


async def test_update_user_role_change_is_audited(client, admin_headers, create_test_user, session_factory):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    user = await create_test_user("audited-role@example.com", "pass123")
    await client.patch(
        f"/api/admin/users/{user.id}", headers=admin_headers, json={"role": "admin"},
    )

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "user.role_change")
        )
        assert entry is not None
        assert entry.target_id == str(user.id)


async def test_invited_user_has_pending_invite_status(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())

    res = await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "pending-invitee@example.com", "role": "user"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["invite_status"] == "pending"


async def test_accepted_invite_has_no_invite_status(
    client, admin_headers, session_factory, monkeypatch
):
    from sqlalchemy import select
    from app.core.security import create_invite_token
    from app.models.user import User

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())
    await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "will-accept@example.com", "role": "user"},
    )

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "will-accept@example.com"))
        token = create_invite_token(row.id)

    res = await client.post(
        "/api/auth/accept-invite", json={"token": token, "password": "newpassword123"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["user"]["invite_status"] is None
    assert res.json()["user"]["is_active"] is True

    res_list = await client.get("/api/admin/users", headers=admin_headers)
    accepted_id = next(
        u["id"] for u in res_list.json() if u["email"] == "will-accept@example.com"
    )
    res_deactivate = await client.patch(
        f"/api/admin/users/{accepted_id}", headers=admin_headers, json={"is_active": False},
    )
    assert res_deactivate.status_code == 200
    assert res_deactivate.json()["invite_status"] is None
    assert res_deactivate.json()["is_active"] is False


async def test_resend_invite_requires_admin(client, auth_headers):
    res = await client.post(
        "/api/admin/users/00000000-0000-0000-0000-000000000000/resend-invite",
        headers=auth_headers,
    )
    assert res.status_code == 403


async def test_resend_invite_resets_expiry_and_resends_email(
    client, admin_headers, session_factory, monkeypatch
):
    from sqlalchemy import select
    from app.models.user import User

    sent = {}

    async def fake_send_user_invite(**kwargs):
        sent.update(kwargs)
        return True

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", fake_send_user_invite)

    await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "resend-me@example.com", "role": "user"},
    )
    sent.clear()

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "resend-me@example.com"))
        user_id = row.id
        original_invited_at = row.invited_at

    res = await client.post(
        f"/api/admin/users/{user_id}/resend-invite", headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["invite_status"] == "pending"
    assert sent["to_email"] == "resend-me@example.com"

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "resend-me@example.com"))
        assert row.invited_at > original_invited_at


async def test_resend_invite_rejects_already_accepted_user(
    client, admin_headers, create_test_user
):
    user = await create_test_user("already-active@example.com", "pass123")
    res = await client.post(
        f"/api/admin/users/{user.id}/resend-invite", headers=admin_headers,
    )
    assert res.status_code == 400


async def test_resend_invite_404_for_missing_user(client, admin_headers):
    res = await client.post(
        "/api/admin/users/00000000-0000-0000-0000-000000000000/resend-invite",
        headers=admin_headers,
    )
    assert res.status_code == 404


async def test_cancel_invite_requires_admin(client, auth_headers):
    res = await client.delete(
        "/api/admin/users/00000000-0000-0000-0000-000000000000", headers=auth_headers,
    )
    assert res.status_code == 403


async def test_cancel_invite_deletes_pending_user(
    client, admin_headers, session_factory, monkeypatch
):
    from sqlalchemy import select
    from app.models.user import User

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())
    await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "cancel-me@example.com", "role": "user"},
    )

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "cancel-me@example.com"))
        user_id = row.id

    res = await client.delete(f"/api/admin/users/{user_id}", headers=admin_headers)
    assert res.status_code == 204

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "cancel-me@example.com"))
        assert row is None


async def test_cancel_invite_rejects_already_accepted_user(
    client, admin_headers, create_test_user
):
    user = await create_test_user("cannot-cancel@example.com", "pass123")
    res = await client.delete(f"/api/admin/users/{user.id}", headers=admin_headers)
    assert res.status_code == 400


async def test_cancel_invite_is_audited(client, admin_headers, session_factory, monkeypatch):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog
    from app.models.user import User

    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())
    await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "cancel-audited@example.com", "role": "user"},
    )

    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == "cancel-audited@example.com"))
        user_id = row.id

    await client.delete(f"/api/admin/users/{user_id}", headers=admin_headers)

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "user.invite_cancel")
        )
        assert entry is not None
        assert entry.target_id == "cancel-audited@example.com"


@pytest.mark.pg
async def test_invite_user_rejects_an_email_that_exists_in_a_different_tenant(pg_session_factory, monkeypatch):
    """Real bug, only reproducible against real Postgres RLS (SQLite can't
    enforce it, which is why every other test in this file -- including
    test_invite_user_rejects_an_already_registered_email, which only covers
    the same-tenant case -- never caught it).

    The pre-check used to run through the RLS-scoped session, which only
    sees rows in the inviting admin's own tenant. User.email is unique
    platform-wide, so an email that exists in a DIFFERENT tenant passed the
    check invisibly and then hit an uncaught IntegrityError on flush --
    a raw 500, not a 409, on the very first attempt. Confirms the fix
    (PlatformDb pre-check + IntegrityError catch) returns a clean 409.
    """
    import uuid
    from fastapi import HTTPException
    from app.core.security import hash_password
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.domains.identity.routers import admin_users as admin_users_router
    from app.domains.identity.schemas import UserInviteCreate
    from app.models import Tenant, User

    monkeypatch.setattr(db_session, "async_session_factory", pg_session_factory)
    monkeypatch.setattr(admin_users_router, "send_user_invite", lambda **kw: _true())

    admin_tenant_id = uuid.uuid4()
    other_tenant_id = uuid.uuid4()
    async with pg_session_factory() as s:
        s.add_all([
            Tenant(id=admin_tenant_id, slug="admin-home-pg", name="Admin Home"),
            Tenant(id=other_tenant_id, slug="other-tenant-pg", name="Other Tenant"),
        ])
        await s.commit()

    async with pg_session_factory() as s:
        admin_user = User(
            tenant_id=admin_tenant_id, email="inviter@example.com",
            password_hash=hash_password("x"), role="admin",
        )
        existing_elsewhere = User(
            tenant_id=other_tenant_id, email="shared@example.com",
            password_hash=hash_password("x"), role="user",
        )
        s.add_all([admin_user, existing_elsewhere])
        await s.commit()
        await s.refresh(admin_user)

    token = set_current_tenant(admin_tenant_id)
    try:
        async with db_session.tenant_scoped_session() as scoped_db, pg_session_factory() as platform_db:
            with pytest.raises(HTTPException) as exc_info:
                await admin_users_router.invite_user.__wrapped__(
                    request=None,
                    user=admin_user,
                    db=scoped_db,
                    pdb=platform_db,
                    body=UserInviteCreate(email="shared@example.com", role="user"),
                )
            assert exc_info.value.status_code == 409
    finally:
        reset_current_tenant(token)


async def test_admin_can_invite_a_user_as_analyst(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.domains.identity.routers.admin_users.send_user_invite", lambda **kw: _true())

    res = await client.post(
        "/api/admin/users/invite", headers=admin_headers,
        json={"email": "newanalyst@example.com", "role": "analyst"},
    )
    assert res.status_code == 201
    assert res.json()["role"] == "analyst"


async def test_admin_can_change_a_users_role_to_analyst(client, admin_headers, session_factory):
    from app.models.user import User, UserRole as UR
    async with session_factory() as session:
        u = User(email="tochange@example.com", password_hash="x", role=UR.USER)
        session.add(u)
        await session.commit()
        await session.refresh(u)
        user_id = u.id

    res = await client.patch(
        f"/api/admin/users/{user_id}", headers=admin_headers, json={"role": "analyst"},
    )
    assert res.status_code == 200
    assert res.json()["role"] == "analyst"
