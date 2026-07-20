import pytest

from app.core.security import create_access_token

pytestmark = pytest.mark.asyncio

CREDS = {"email": "alice@example.com", "password": "password123"}


async def test_login_success(client, create_test_user):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    res = await client.post("/api/auth/login", json=CREDS)
    assert res.status_code == 200
    assert res.json()["access_token"]


async def test_login_wrong_password(client, create_test_user):
    await create_test_user(CREDS["email"], CREDS["password"])
    res = await client.post(
        "/api/auth/login", json={"email": CREDS["email"], "password": "wrong-password"}
    )
    assert res.status_code == 401


async def test_login_nonexistent_user(client):
    res = await client.post("/api/auth/login", json=CREDS)
    assert res.status_code == 401


async def test_login_rejects_deactivated_user(client, create_test_user, session_factory):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    async with session_factory() as session:
        row = await session.get(type(user), user.id)
        row.is_active = False
        await session.commit()

    res = await client.post("/api/auth/login", json=CREDS)
    assert res.status_code == 401


async def test_accept_invite_activates_the_account_and_sets_password(
    client, session_factory
):
    from app.core.security import create_invite_token
    from app.models.user import User

    async with session_factory() as session:
        pending = User(
            email="invitee@example.com",
            password_hash="unusable-placeholder",
            role="user",
            is_active=False,
        )
        session.add(pending)
        await session.commit()
        await session.refresh(pending)
        user_id = pending.id

    token = create_invite_token(user_id)
    res = await client.post(
        "/api/auth/accept-invite", json={"token": token, "password": "new-password-123"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["access_token"]

    login_res = await client.post(
        "/api/auth/login", json={"email": "invitee@example.com", "password": "new-password-123"},
    )
    assert login_res.status_code == 200


async def test_accept_invite_rejects_an_already_activated_account(client, create_test_user):
    from app.core.security import create_invite_token

    user = await create_test_user("already-active@example.com", "password123")
    token = create_invite_token(user.id)

    res = await client.post(
        "/api/auth/accept-invite", json={"token": token, "password": "new-password-123"},
    )
    assert res.status_code == 400


async def test_accept_invite_rejects_a_garbage_token(client):
    res = await client.post(
        "/api/auth/accept-invite", json={"token": "not-a-real-token", "password": "new-password-123"},
    )
    assert res.status_code == 401


async def test_accept_invite_rejects_a_login_token_used_as_invite(client, create_test_user):
    """A stolen/leaked session token must not double as a way to reset the
    account's password."""
    from app.core.security import create_access_token

    user = await create_test_user("someone@example.com", "password123")
    login_token = create_access_token(user.id, user.role, user.tenant_id)

    res = await client.post(
        "/api/auth/accept-invite", json={"token": login_token, "password": "new-password-123"},
    )
    assert res.status_code == 401


async def test_login_is_rate_limited(client, create_test_user, monkeypatch):
    """Unlike /access-requests, /auth/login had no rate limit at all -- a
    brute-force attempt against a known email could hammer it unthrottled."""
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_login", "3/minute")
    await create_test_user(CREDS["email"], CREDS["password"])

    wrong_creds = {"email": CREDS["email"], "password": "wrong-password"}
    for _ in range(3):
        res = await client.post("/api/auth/login", json=wrong_creds)
        assert res.status_code == 401

    res = await client.post("/api/auth/login", json=wrong_creds)
    assert res.status_code == 429


async def test_me_requires_auth(client):
    res = await client.get("/api/auth/me")
    assert res.status_code == 401


async def test_me_with_token(client, create_test_user):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    token = create_access_token(user.id, user.role, user.tenant_id)
    res = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["email"] == CREDS["email"]


async def test_login_case_insensitive_email(client, create_test_user):
    await create_test_user("user@example.com", "password123")
    res = await client.post(
        "/api/auth/login", json={"email": "USER@EXAMPLE.COM", "password": "password123"}
    )
    assert res.status_code == 200
    assert res.json()["access_token"]


async def test_new_user_defaults_to_french(client, create_test_user):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    token = create_access_token(user.id, user.role, user.tenant_id)
    res = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.json()["preferred_language"] == "fr"


async def test_update_preferred_language(client, create_test_user):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    token = create_access_token(user.id, user.role, user.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.patch(
        "/api/auth/me/preferences", headers=headers, json={"preferred_language": "en"}
    )
    assert res.status_code == 200
    assert res.json()["preferred_language"] == "en"

    res = await client.get("/api/auth/me", headers=headers)
    assert res.json()["preferred_language"] == "en"


async def test_update_preferred_language_rejects_unknown_locale(client, create_test_user):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    token = create_access_token(user.id, user.role, user.tenant_id)
    res = await client.patch(
        "/api/auth/me/preferences",
        headers={"Authorization": f"Bearer {token}"},
        json={"preferred_language": "de"},
    )
    assert res.status_code == 422


async def test_update_preferred_language_requires_auth(client):
    res = await client.patch("/api/auth/me/preferences", json={"preferred_language": "en"})
    assert res.status_code == 401


async def test_me_invalid_token(client):
    res = await client.get(
        "/api/auth/me", headers={"Authorization": "Bearer garbage.token.here"}
    )
    assert res.status_code == 401


async def test_me_user_not_found(client, create_test_user, session_factory):
    user = await create_test_user("temp@example.com", "password123")
    token = create_access_token(user.id, user.role, user.tenant_id)
    async with session_factory() as session:
        from sqlalchemy import delete
        from app.models.user import User
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()
    res = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
