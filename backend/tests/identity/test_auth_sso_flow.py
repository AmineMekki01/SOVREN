"""Tests for the OIDC login/callback flow. All external calls (discovery,
token exchange, JWKS) are mocked -- no real IdP is needed."""
import uuid

import pytest

pytestmark = pytest.mark.asyncio

DISCOVERY_DOC = {
    "authorization_endpoint": "https://idp.example.com/authorize",
    "token_endpoint": "https://idp.example.com/token",
    "jwks_uri": "https://idp.example.com/jwks",
}


def _mock_jwks_fetch(monkeypatch):
    """The callback endpoint fetches the JWKS via a plain httpx.AsyncClient
    GET (module-level `httpx` in app.domains.identity.routers.auth, not going through
    fetch_discovery_document) -- every test that reaches jwt.decode() needs
    this mocked too, or it tries a real network call to a fake URL."""
    class FakeJWKSResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"keys": []}

    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url):
            return FakeJWKSResponse()

    monkeypatch.setattr("app.domains.identity.routers.auth.httpx.AsyncClient", FakeAsyncClient)


async def _seed_tenant_with_sso(session_factory, tenant_id, issuer_url="https://idp.example.com"):
    from app.models import Tenant, TenantSSOConfig
    from app.domains.identity.sso import encrypt_client_secret

    async with session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="acme", name="Acme"))
        session.add(TenantSSOConfig(
            tenant_id=tenant_id, provider_name="Okta", client_id="client-abc",
            client_secret_encrypted=encrypt_client_secret("client-secret-xyz"),
            issuer_url=issuer_url, enabled=True,
        ))
        await session.commit()


async def test_sso_login_redirects_to_authorization_endpoint(
    client, session_factory, monkeypatch,
):
    tenant_id = uuid.uuid4()
    await _seed_tenant_with_sso(session_factory, tenant_id)

    async def fake_discovery(issuer_url):
        return DISCOVERY_DOC

    monkeypatch.setattr("app.domains.identity.routers.auth.fetch_discovery_document", fake_discovery)

    r = await client.get("/api/auth/sso/acme/login", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"].startswith("https://idp.example.com/authorize")
    assert "client_id=client-abc" in r.headers["location"]
    assert "code_challenge=" in r.headers["location"]


async def test_sso_login_404s_when_not_enabled(client, session_factory):
    from app.models import Tenant

    async with session_factory() as session:
        session.add(Tenant(id=uuid.uuid4(), slug="no-sso-tenant", name="No SSO"))
        await session.commit()

    r = await client.get("/api/auth/sso/no-sso-tenant/login", follow_redirects=False)
    assert r.status_code == 404


async def test_callback_issues_a_real_jwt_for_an_existing_user(
    client, create_test_user, session_factory, monkeypatch,
):
    tenant_id = uuid.uuid4()
    await _seed_tenant_with_sso(session_factory, tenant_id)

    async with session_factory() as session:
        from app.models.user import User
        user = User(
            tenant_id=tenant_id, email="ssouser@acme.com",
            password_hash="unused-for-sso", role="user", is_active=True,
        )
        session.add(user)
        await session.commit()

    async def fake_discovery(issuer_url):
        return DISCOVERY_DOC

    monkeypatch.setattr("app.domains.identity.routers.auth.fetch_discovery_document", fake_discovery)

    from app.core.redis_state import store_sso_state
    state = "test-state-123"
    await store_sso_state(state, nonce="test-nonce", code_verifier="test-verifier", tenant_slug="acme")

    async def fake_fetch_token(self, token_endpoint, authorization_response, code_verifier):
        return {"id_token": "fake.jwt.token"}

    def fake_jwt_decode(id_token, keys, claims_cls):
        class FakeClaims(dict):
            def validate(self, **kw):
                return None
        return FakeClaims({
            "iss": "https://idp.example.com", "aud": "client-abc",
            "nonce": "test-nonce", "email": "ssouser@acme.com",
        })

    monkeypatch.setattr("app.domains.identity.routers.auth.AsyncOAuth2Client.fetch_token", fake_fetch_token)
    monkeypatch.setattr("app.domains.identity.routers.auth.oidc_jwt.decode", fake_jwt_decode)
    _mock_jwks_fetch(monkeypatch)

    r = await client.get(
        f"/api/auth/sso/acme/callback?state={state}&code=fake-code",
        follow_redirects=False,
    )
    assert r.status_code in (302, 307)
    location = r.headers["location"]
    assert "/sso-callback?code=" in location
    assert "token=" not in location

    exchange_code = location.split("code=", 1)[1]
    exchange_res = await client.post("/api/auth/sso/exchange", json={"code": exchange_code})
    assert exchange_res.status_code == 200
    assert exchange_res.json()["access_token"]
    assert exchange_res.json()["user"]["email"] == "ssouser@acme.com"

    replay_res = await client.post("/api/auth/sso/exchange", json={"code": exchange_code})
    assert replay_res.status_code == 401


async def test_callback_rejects_unknown_email_invite_only_gate(
    client, session_factory, monkeypatch,
):
    tenant_id = uuid.uuid4()
    await _seed_tenant_with_sso(session_factory, tenant_id)

    async def fake_discovery(issuer_url):
        return DISCOVERY_DOC

    monkeypatch.setattr("app.domains.identity.routers.auth.fetch_discovery_document", fake_discovery)

    from app.core.redis_state import store_sso_state
    state = "test-state-456"
    await store_sso_state(state, nonce="n", code_verifier="c", tenant_slug="acme")

    async def fake_fetch_token(self, token_endpoint, authorization_response, code_verifier):
        return {"id_token": "fake.jwt.token"}

    def fake_jwt_decode(id_token, keys, claims_cls):
        class FakeClaims(dict):
            def validate(self, **kw):
                return None
        return FakeClaims({
            "iss": "https://idp.example.com", "aud": "client-abc",
            "nonce": "n", "email": "never-invited@acme.com",
        })

    monkeypatch.setattr("app.domains.identity.routers.auth.AsyncOAuth2Client.fetch_token", fake_fetch_token)
    monkeypatch.setattr("app.domains.identity.routers.auth.oidc_jwt.decode", fake_jwt_decode)
    _mock_jwks_fetch(monkeypatch)

    r = await client.get(
        f"/api/auth/sso/acme/callback?state={state}&code=fake-code",
        follow_redirects=False,
    )
    assert r.status_code in (302, 307)
    assert "error=" in r.headers["location"]
    assert "token=" not in r.headers["location"]


async def test_callback_rejects_missing_or_expired_state(client, session_factory):
    tenant_id = uuid.uuid4()
    await _seed_tenant_with_sso(session_factory, tenant_id)

    r = await client.get(
        "/api/auth/sso/acme/callback?state=never-stored&code=fake-code",
        follow_redirects=False,
    )
    assert r.status_code in (302, 307)
    assert "error=" in r.headers["location"]


async def test_sso_login_is_rate_limited(client, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_login", "3/minute")

    for _ in range(3):
        r = await client.get("/api/auth/sso/no-such-tenant/login", follow_redirects=False)
        assert r.status_code == 404

    r = await client.get("/api/auth/sso/no-such-tenant/login", follow_redirects=False)
    assert r.status_code == 429


async def test_sso_callback_is_rate_limited(client, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_login", "3/minute")

    for _ in range(3):
        r = await client.get(
            "/api/auth/sso/no-such-tenant/callback",
            params={"state": "bogus", "code": "bogus"},
            follow_redirects=False,
        )
        assert r.status_code != 429

    r = await client.get(
        "/api/auth/sso/no-such-tenant/callback",
        params={"state": "bogus", "code": "bogus"},
        follow_redirects=False,
    )
    assert r.status_code == 429


async def test_callback_refuses_an_email_belonging_to_another_tenant(
    client, session_factory, monkeypatch,
):
    """A tenant's IdP must not be able to authenticate another tenant's user.

    The callback resolved the user by email alone, on a PlatformDb session that
    bypasses RLS, and then minted the token with *that user's* tenant_id rather
    than the tenant whose IdP just authenticated. Since a tenant admin
    configures their own issuer_url and client_id, pointing that at an IdP they
    control and asserting someone else's email was a full account takeover
    across tenants.
    """
    from app.models import Tenant
    from app.models.user import User

    acme_id = uuid.uuid4()
    await _seed_tenant_with_sso(session_factory, acme_id)

    victim_tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=victim_tenant_id, slug="guild", name="Guild Labs"))
        session.add(User(
            tenant_id=victim_tenant_id, email="ceo@guild.com",
            password_hash="unused", role="admin", is_active=True,
        ))
        await session.commit()

    async def fake_discovery(issuer_url):
        return DISCOVERY_DOC

    monkeypatch.setattr("app.domains.identity.routers.auth.fetch_discovery_document", fake_discovery)

    from app.core.redis_state import store_sso_state
    state = "cross-tenant-state"
    await store_sso_state(state, nonce="n", code_verifier="c", tenant_slug="acme")

    async def fake_fetch_token(self, token_endpoint, authorization_response, code_verifier):
        return {"id_token": "fake.jwt.token"}

    def fake_jwt_decode(id_token, keys, claims_cls):
        class FakeClaims(dict):
            def validate(self, **kw):
                return None

        return FakeClaims({
            "iss": "https://idp.example.com", "aud": "client-abc",
            "nonce": "n", "email": "ceo@guild.com",
        })

    monkeypatch.setattr("app.domains.identity.routers.auth.AsyncOAuth2Client.fetch_token", fake_fetch_token)
    monkeypatch.setattr("app.domains.identity.routers.auth.oidc_jwt.decode", fake_jwt_decode)
    _mock_jwks_fetch(monkeypatch)

    r = await client.get(
        f"/api/auth/sso/acme/callback?state={state}&code=fake-code",
        follow_redirects=False,
    )
    assert r.status_code in (302, 307)
    assert "error=" in r.headers["location"], r.headers["location"]
    assert "/sso-callback?code=" not in r.headers["location"], r.headers["location"]
