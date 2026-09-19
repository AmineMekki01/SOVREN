"""Tests for the admin SSO settings API."""
import pytest

pytestmark = pytest.mark.asyncio

FULL_BODY = {
    "provider_name": "Okta",
    "client_id": "abc123",
    "client_secret": "shh-secret",
    "issuer_url": "https://tenant.okta.com",
    "enabled": True,
}


@pytest.fixture(autouse=True)
def public_issuer_validation(monkeypatch):
    async def validate(issuer_url: str) -> str:
        return issuer_url.rstrip("/")

    monkeypatch.setattr("app.domains.identity.routers.admin_sso.validate_issuer_url", validate)


async def test_get_defaults_to_empty_disabled(client, admin_headers):
    r = await client.get("/api/admin/sso-settings", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] is False
    assert body["client_secret_set"] is False


async def test_put_saves_settings_and_get_reflects_them(client, admin_headers):
    r = await client.put("/api/admin/sso-settings", headers=admin_headers, json=FULL_BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["provider_name"] == "Okta"
    assert body["client_id"] == "abc123"
    assert body["issuer_url"] == "https://tenant.okta.com"
    assert body["enabled"] is True
    assert body["client_secret_set"] is True
    assert "client_secret" not in body
    r2 = await client.get("/api/admin/sso-settings", headers=admin_headers)
    assert r2.json()["client_secret_set"] is True


async def test_put_rejects_non_https_issuer(client, admin_headers, monkeypatch):
    from app.domains.identity.sso import validate_issuer_url

    monkeypatch.setattr("app.domains.identity.routers.admin_sso.validate_issuer_url", validate_issuer_url)
    response = await client.put(
        "/api/admin/sso-settings",
        headers=admin_headers,
        json={**FULL_BODY, "issuer_url": "http://idp.example.com"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


async def test_put_without_secret_keeps_existing_one(client, admin_headers, session_factory):
    await client.put("/api/admin/sso-settings", headers=admin_headers, json=FULL_BODY)

    body_no_secret = {**FULL_BODY, "provider_name": "Azure AD", "client_secret": None}
    r = await client.put("/api/admin/sso-settings", headers=admin_headers, json=body_no_secret)
    assert r.status_code == 200
    assert r.json()["provider_name"] == "Azure AD"
    assert r.json()["client_secret_set"] is True

    from sqlalchemy import select
    from app.models import TenantSSOConfig

    async with session_factory() as session:
        row = await session.scalar(select(TenantSSOConfig))
        from app.domains.identity.sso import decrypt_client_secret
        assert decrypt_client_secret(row.client_secret_encrypted) == "shh-secret"


async def test_non_admin_cannot_read_or_write(client, auth_headers):
    r = await client.get("/api/admin/sso-settings", headers=auth_headers)
    assert r.status_code == 403
    r2 = await client.put("/api/admin/sso-settings", headers=auth_headers, json=FULL_BODY)
    assert r2.status_code == 403


async def test_test_connection_reports_success(client, admin_headers, monkeypatch):
    async def fake_discovery(issuer_url):
        assert issuer_url == "https://tenant.okta.com"
        return {
            "issuer": "https://tenant.okta.com",
            "authorization_endpoint": "https://tenant.okta.com/authorize",
            "token_endpoint": "https://tenant.okta.com/token",
            "jwks_uri": "https://tenant.okta.com/jwks",
        }

    monkeypatch.setattr("app.domains.identity.routers.admin_sso.fetch_discovery_document", fake_discovery)

    r = await client.post(
        "/api/admin/sso-settings/test", headers=admin_headers,
        json={"issuer_url": "https://tenant.okta.com"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body == {"ok": True}


async def test_test_connection_reports_failure(client, admin_headers, monkeypatch):
    async def fake_discovery_fails(issuer_url):
        return None

    monkeypatch.setattr("app.domains.identity.routers.admin_sso.fetch_discovery_document", fake_discovery_fails)

    r = await client.post(
        "/api/admin/sso-settings/test", headers=admin_headers,
        json={"issuer_url": "https://bad-issuer.example.com"},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is False
