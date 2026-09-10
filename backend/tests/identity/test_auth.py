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


async def test_login_hashes_a_password_even_for_a_nonexistent_user(client, monkeypatch):
    """Regression: verify_password used to be skipped entirely (via `or`
    short-circuiting on `user is None`) whenever no account matched, making
    response time a timing side-channel for email enumeration. It must now
    always run, against a dummy hash when there's no real user."""
    from app.domains.identity.routers import auth as auth_module

    calls = []
    original = auth_module.verify_password

    def spy(plain, hashed):
        calls.append(hashed)
        return original(plain, hashed)

    monkeypatch.setattr(auth_module, "verify_password", spy)

    res = await client.post("/api/auth/login", json=CREDS)

    assert res.status_code == 401
    assert calls == [auth_module._DUMMY_PASSWORD_HASH]


async def test_login_hashes_the_real_password_for_a_deactivated_user(
    client, create_test_user, session_factory, monkeypatch
):
    """Same timing gap existed for deactivated accounts: `not user.is_active`
    short-circuited before verify_password ever ran."""
    from app.domains.identity.routers import auth as auth_module

    user = await create_test_user(CREDS["email"], CREDS["password"])
    async with session_factory() as session:
        row = await session.get(type(user), user.id)
        row.is_active = False
        await session.commit()

    calls = []
    original = auth_module.verify_password

    def spy(plain, hashed):
        calls.append(hashed)
        return original(plain, hashed)

    monkeypatch.setattr(auth_module, "verify_password", spy)

    res = await client.post("/api/auth/login", json=CREDS)

    assert res.status_code == 401
    assert calls == [user.password_hash]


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


async def test_accept_invite_is_rate_limited(client, monkeypatch):
    """Unlike login/SSO, /auth/accept-invite had no rate limit at all --
    an unthrottled guessing surface against the invite token if it were
    ever short or predictable, same class of gap as test_login_is_rate_limited."""
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_login", "3/minute")

    bad_body = {"token": "not-a-real-token", "password": "new-password-123"}
    for _ in range(3):
        res = await client.post("/api/auth/accept-invite", json=bad_body)
        assert res.status_code == 401

    res = await client.post("/api/auth/accept-invite", json=bad_body)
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


async def test_me_rejects_a_live_token_after_the_user_is_deactivated(
    client, create_test_user, session_factory
):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    token = create_access_token(user.id, user.role, user.tenant_id)

    async with session_factory() as session:
        row = await session.get(type(user), user.id)
        row.is_active = False
        await session.commit()

    res = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401


async def test_sso_exchange_rejects_an_unknown_code(client):
    res = await client.post("/api/auth/sso/exchange", json={"code": "never-issued"})
    assert res.status_code == 401


async def test_ws_ticket_requires_auth(client):
    res = await client.post("/api/auth/ws-ticket")
    assert res.status_code == 401


async def test_ws_ticket_is_single_use(client, create_test_user):
    await create_test_user(CREDS["email"], CREDS["password"])
    login_res = await client.post("/api/auth/login", json=CREDS)
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ticket_res = await client.post("/api/auth/ws-ticket", headers=headers)
    assert ticket_res.status_code == 200
    ticket = ticket_res.json()["ticket"]

    from app.core.redis_state import pop_exchange_code

    redeemed = await pop_exchange_code(ticket)
    assert redeemed is not None

    assert await pop_exchange_code(ticket) is None


async def test_logout_revokes_the_calling_token_immediately(client, create_test_user):
    await create_test_user(CREDS["email"], CREDS["password"])
    login_res = await client.post("/api/auth/login", json=CREDS)
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.post("/api/auth/logout", headers=headers)
    assert res.status_code == 204

    res = await client.get("/api/auth/me", headers=headers)
    assert res.status_code == 401


async def test_logout_revokes_every_earlier_token_not_just_the_calling_one(
    client, create_test_user
):
    user = await create_test_user(CREDS["email"], CREDS["password"])
    older_token = create_access_token(user.id, user.role, user.tenant_id)

    login_res = await client.post("/api/auth/login", json=CREDS)
    newer_token = login_res.json()["access_token"]

    res = await client.post(
        "/api/auth/logout", headers={"Authorization": f"Bearer {newer_token}"}
    )
    assert res.status_code == 204

    res = await client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {older_token}"}
    )
    assert res.status_code == 401


async def test_logout_requires_auth(client):
    res = await client.post("/api/auth/logout")
    assert res.status_code == 401


async def test_second_login_does_not_kill_the_first_session(client, create_test_user):
    """Per-session refresh tokens: logging in on a second device must not
    invalidate the refresh cookie on the first. Before per-session rotation,
    every login bumped a global counter that revoked all prior refresh
    tokens, so opening the admin console in a system browser (separate cookie
    jar) logged out the Electron app."""
    await create_test_user(CREDS["email"], CREDS["password"])

    first_login = await client.post("/api/auth/login", json=CREDS)
    first_cookie = first_login.cookies.get("sovren_refresh")
    assert first_cookie

    second_login = await client.post("/api/auth/login", json=CREDS)
    second_cookie = second_login.cookies.get("sovren_refresh")
    assert second_cookie
    assert second_cookie != first_cookie

    refresh_res = await client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"sovren_refresh={first_cookie}"},
    )
    assert refresh_res.status_code == 200
    assert refresh_res.json()["access_token"]


async def test_replayed_refresh_token_only_kills_its_own_session(
    client, create_test_user
):
    """A replayed refresh token revokes only the session it belongs to, not
    every session the user has. Two separate logins create two sessions; a
    replay against the first must leave the second's refresh working."""
    await create_test_user(CREDS["email"], CREDS["password"])

    first_login = await client.post("/api/auth/login", json=CREDS)
    first_cookie = first_login.cookies.get("sovren_refresh")
    assert first_cookie

    second_login = await client.post("/api/auth/login", json=CREDS)
    second_cookie = second_login.cookies.get("sovren_refresh")
    assert second_cookie

    rot1 = await client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"sovren_refresh={first_cookie}"},
    )
    assert rot1.status_code == 200
    rotated_cookie = rot1.cookies.get("sovren_refresh")
    assert rotated_cookie

    rot2 = await client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"sovren_refresh={rotated_cookie}"},
    )
    assert rot2.status_code == 200

    replay = await client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"sovren_refresh={first_cookie}"},
    )
    assert replay.status_code == 401

    ok = await client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"sovren_refresh={second_cookie}"},
    )
    assert ok.status_code == 200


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


async def test_me_expired_token(client, create_test_user):
    """A garbled/fake token (test_me_invalid_token) exercises a different
    failure path than a properly-signed token whose exp has simply passed --
    PyJWT's own expiry check, not signature verification. Nothing else in
    this file builds one, so a regression there (a library upgrade dropping
    exp verification, a refactor skipping it) would go uncaught."""
    import jwt
    from datetime import UTC, datetime, timedelta
    from app.core.config import settings
    from app.core.security import ALGORITHM

    user = await create_test_user(CREDS["email"], CREDS["password"])
    expired_token = jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role,
            "tenant_id": str(user.tenant_id),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
            "iat": datetime.now(UTC) - timedelta(minutes=2),
        },
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )
    res = await client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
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


async def test_login_resolve_returns_password_for_unknown_email(client):
    r = await client.post("/api/auth/login/resolve", json={"email": "nobody@example.com"})
    assert r.status_code == 200
    assert r.json() == {"method": "password", "sso_login_url": None}


async def test_login_resolve_returns_password_when_sso_disabled(
    client, create_test_user,
):
    user = await create_test_user("no-sso@example.com", "pass123")
    r = await client.post("/api/auth/login/resolve", json={"email": user.email})
    assert r.status_code == 200
    assert r.json() == {"method": "password", "sso_login_url": None}


async def test_login_resolve_returns_sso_when_enabled(
    client, create_test_user, session_factory,
):
    from sqlalchemy import select
    from app.models import Tenant, TenantSSOConfig

    user = await create_test_user("sso-user@example.com", "pass123")

    # create_test_user's default tenant_id (DEFAULT_TEST_TENANT in conftest.py)
    # has no real Tenant row -- nothing in conftest.py ever inserts one.
    # TenantSSOConfig.tenant_id and the endpoint's own Tenant lookup both
    # need a real row, so seed one explicitly here (same pattern as
    # test_platform_tenants.py's `a_tenant` fixture).
    async with session_factory() as session:
        session.add(Tenant(id=user.tenant_id, slug="test-tenant", name="Test"))
        session.add(TenantSSOConfig(
            tenant_id=user.tenant_id, provider_name="Okta", client_id="abc",
            issuer_url="https://idp.example.com", enabled=True,
        ))
        await session.commit()

    r = await client.post("/api/auth/login/resolve", json={"email": user.email})
    assert r.status_code == 200
    body = r.json()
    assert body["method"] == "sso"
    assert body["sso_login_url"] == "/api/auth/sso/test-tenant/login"
