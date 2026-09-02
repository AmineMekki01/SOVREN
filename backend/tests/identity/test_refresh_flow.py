import pytest

from app.core.config import settings as app_settings
from app.domains.identity.routers import auth as auth_router
from app.domains.identity.cookies import REFRESH_COOKIE_NAME

pytestmark = pytest.mark.asyncio


async def _refresh_with(client, cookie: str):
    """Send an exact refresh cookie value, bypassing the client's jar.

    Setting the value through client.cookies with an explicit domain/path
    silently fails to match the request, so the endpoint saw no cookie at all
    and every "rejected" assertion passed for the wrong reason.
    """
    client.cookies.clear()
    return await client.post(
        "/api/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE_NAME}={cookie}"}
    )


async def _login(client, email: str) -> str:
    res = await client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def test_login_sets_an_httponly_refresh_cookie(client, create_test_user):
    await create_test_user("cookie@example.com", "password123")
    res = await client.post(
        "/api/auth/login", json={"email": "cookie@example.com", "password": "password123"}
    )
    assert res.status_code == 200
    raw = res.headers["set-cookie"].lower()
    assert REFRESH_COOKIE_NAME in raw
    assert "httponly" in raw
    assert "samesite=strict" in raw
    assert "path=/api/auth" in raw


async def test_the_cookie_is_secure_by_default(client, create_test_user, monkeypatch):
    """The flag comes from config, not from the request scheme. Deriving it
    from the scheme fails open: uvicorn only trusts X-Forwarded-Proto from the
    addresses in --forwarded-allow-ips, so an HTTPS request arriving through a
    proxy on an unlisted address reads as plain HTTP and silently drops Secure.
    The test client speaks http, so this passing over http is the whole point.
    """
    monkeypatch.setattr(app_settings, "cookie_secure", True)
    await create_test_user("secure@example.com", "password123")

    res = await client.post(
        "/api/auth/login", json={"email": "secure@example.com", "password": "password123"}
    )

    assert "secure" in res.headers["set-cookie"].lower()


async def test_the_secure_flag_can_be_turned_off_for_local_http(client, create_test_user):
    """Browsers refuse a Secure cookie on http://localhost, so development needs
    the opt-out that docker-compose sets. The autouse fixture already pins it
    off, which is exactly the development posture under test."""
    await create_test_user("insecure@example.com", "password123")

    res = await client.post(
        "/api/auth/login", json={"email": "insecure@example.com", "password": "password123"}
    )

    assert "secure" not in res.headers["set-cookie"].lower()


async def test_the_access_token_is_not_in_the_cookie(client, create_test_user):
    """Only the refresh token is a cookie. The access token stays in the
    Authorization header, which is what keeps the API free of CSRF surface."""
    await create_test_user("c2@example.com", "password123")
    access = await _login(client, "c2@example.com")
    assert client.cookies.get(REFRESH_COOKIE_NAME) != access


async def test_refresh_issues_a_token_and_rotates_the_cookie(client, create_test_user):
    """The access token is not asserted to differ: minted in the same second
    with the same claims it is byte-identical, which is fine. Rotation of the
    refresh cookie is the property that matters."""
    await create_test_user("r1@example.com", "password123")
    await _login(client, "r1@example.com")
    before = client.cookies.get(REFRESH_COOKIE_NAME)

    res = await client.post("/api/auth/refresh")
    assert res.status_code == 200, res.text
    assert res.json()["access_token"]
    assert client.cookies.get(REFRESH_COOKIE_NAME) != before


async def test_replaying_a_rotated_refresh_token_revokes_every_session(
    client, create_test_user, monkeypatch
):
    """Rotation means the old token is dead. Seeing it again means someone kept
    a copy, so the safe response is killing the whole family rather than just
    rejecting the one request. Grace is zeroed so the replay lands outside the
    concurrent-refresh window covered by the test below."""
    monkeypatch.setattr(auth_router, "_ROTATION_GRACE_SECONDS", 0)
    await create_test_user("r2@example.com", "password123")
    await _login(client, "r2@example.com")
    stolen = client.cookies.get(REFRESH_COOKIE_NAME)

    assert (await client.post("/api/auth/refresh")).status_code == 200

    assert (await _refresh_with(client, stolen)).status_code == 401

    client.cookies.clear()
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_logout_clears_the_cookie(client, create_test_user):
    user = await create_test_user("r3@example.com", "password123")
    access = await _login(client, "r3@example.com")
    res = await client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access}"})
    assert res.status_code == 204
    raw = res.headers.get("set-cookie", "").lower()
    assert REFRESH_COOKIE_NAME in raw
    assert "max-age=0" in raw or 'sovren_refresh=""' in raw or "sovren_refresh=;" in raw
    assert user is not None


async def test_refresh_without_a_cookie_is_401(client):
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_an_access_token_cannot_be_used_as_a_refresh_cookie(client, create_test_user):
    """Both are signed with the same secret; only the typ claim separates them."""
    await create_test_user("r4@example.com", "password123")
    access = await _login(client, "r4@example.com")
    assert (await _refresh_with(client, access)).status_code == 401


async def test_a_second_tab_refreshing_the_same_cookie_is_not_treated_as_theft(
    client, create_test_user
):
    """Two tabs share one cookie jar, so both can send the value they read
    before either rotation landed. The loser looks identical to a replay, and
    revoking on it logged people out for opening a second tab."""
    await create_test_user("race@example.com", "password123")
    await _login(client, "race@example.com")
    shared = client.cookies.get(REFRESH_COOKIE_NAME)

    assert (await client.post("/api/auth/refresh")).status_code == 200
    current = client.cookies.get(REFRESH_COOKIE_NAME)

    loser = await _refresh_with(client, shared)
    assert loser.status_code == 200, loser.text
    assert loser.json()["access_token"]

    # The winner's cookie must still work: the point is that nothing was revoked.
    assert (await _refresh_with(client, current)).status_code == 200


async def test_a_cookie_two_rotations_behind_is_still_theft(client, create_test_user):
    """The grace window only ever forgives the immediately previous token."""
    await create_test_user("old@example.com", "password123")
    await _login(client, "old@example.com")
    stale = client.cookies.get(REFRESH_COOKIE_NAME)

    assert (await client.post("/api/auth/refresh")).status_code == 200
    assert (await client.post("/api/auth/refresh")).status_code == 200

    assert (await _refresh_with(client, stale)).status_code == 401


async def test_a_logged_out_cookie_does_not_get_the_grace_window(client, create_test_user):
    """Logout bumps the version too, so a cookie sent moments later is exactly
    one behind and inside the window -- the revocation cutoff has to be checked
    before the grace branch or logout would not stick."""
    await create_test_user("gone@example.com", "password123")
    access = await _login(client, "gone@example.com")
    cookie = client.cookies.get(REFRESH_COOKIE_NAME)

    res = await client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access}"})
    assert res.status_code == 204

    assert (await _refresh_with(client, cookie)).status_code == 401
