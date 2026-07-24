"""Tests for app.domains.identity.sso for encryption helpers and OIDC discovery."""
import httpx
import pytest

from app.domains.identity import sso

pytestmark = pytest.mark.asyncio


async def _no_sleep(*_a, **_kw):
    return None


def test_encrypt_decrypt_round_trips():
    encrypted = sso.encrypt_client_secret("my-super-secret")
    assert encrypted != "my-super-secret"
    assert sso.decrypt_client_secret(encrypted) == "my-super-secret"


async def test_fetch_discovery_document_returns_parsed_json(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "authorization_endpoint": "https://idp.example.com/authorize",
                "token_endpoint": "https://idp.example.com/token",
                "jwks_uri": "https://idp.example.com/jwks",
            }

    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url):
            assert url == "https://idp.example.com/.well-known/openid-configuration"
            return FakeResponse()

    monkeypatch.setattr(sso.httpx, "AsyncClient", FakeAsyncClient)

    doc = await sso.fetch_discovery_document("https://idp.example.com")
    assert doc["authorization_endpoint"] == "https://idp.example.com/authorize"
    assert doc["token_endpoint"] == "https://idp.example.com/token"
    assert doc["jwks_uri"] == "https://idp.example.com/jwks"


async def test_fetch_discovery_document_strips_trailing_slash(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {}

    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url):
            captured["url"] = url
            return FakeResponse()

    monkeypatch.setattr(sso.httpx, "AsyncClient", FakeAsyncClient)

    await sso.fetch_discovery_document("https://idp.example.com/")
    assert captured["url"] == "https://idp.example.com/.well-known/openid-configuration"


async def test_fetch_discovery_document_returns_none_on_failure(monkeypatch):
    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, *a, **kw):
            raise RuntimeError("connection refused")

    monkeypatch.setattr(sso.httpx, "AsyncClient", FakeAsyncClient)

    doc = await sso.fetch_discovery_document("https://idp.example.com")
    assert doc is None


async def test_fetch_discovery_document_retries_transient_dns_error(monkeypatch):
    """A DNS blip (httpx.ConnectError) on the first attempt should not sink
    the whole request -- a retry immediately after commonly succeeds, as
    seen with intermittent Docker Desktop DNS resolution failures."""
    calls = {"count": 0}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"issuer": "https://idp.example.com"}

    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, url):
            calls["count"] += 1
            if calls["count"] == 1:
                raise httpx.ConnectError("Name or service not known")
            return FakeResponse()

    monkeypatch.setattr(sso.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(sso.asyncio, "sleep", _no_sleep)

    doc = await sso.fetch_discovery_document("https://idp.example.com")
    assert doc == {"issuer": "https://idp.example.com"}
    assert calls["count"] == 2


async def test_fetch_discovery_document_gives_up_after_max_attempts(monkeypatch):
    calls = {"count": 0}

    class FakeAsyncClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

        async def get(self, *a, **kw):
            calls["count"] += 1
            raise httpx.ConnectError("Name or service not known")

    monkeypatch.setattr(sso.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(sso.asyncio, "sleep", _no_sleep)

    doc = await sso.fetch_discovery_document("https://idp.example.com")
    assert doc is None
    assert calls["count"] == sso._MAX_ATTEMPTS
