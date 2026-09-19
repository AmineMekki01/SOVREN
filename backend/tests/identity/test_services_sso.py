"""Security and transport tests for tenant-configured OIDC providers."""

import ipaddress
import socket

import httpx
import pytest

from app.core.public_https import UnsafeEndpointError
from app.domains.identity import sso


ISSUER = "https://idp.example.com"
DISCOVERY = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/authorize",
    "token_endpoint": f"{ISSUER}/token",
    "jwks_uri": f"{ISSUER}/jwks",
}


async def _public_resolver(*_args):
    return (ipaddress.ip_address("93.184.216.34"),)


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(sso, "resolve_public_addresses", _public_resolver)


def _transport(document: object, status_code: int = 200) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _request: httpx.Response(status_code, json=document))


def test_encrypt_decrypt_round_trips():
    encrypted = sso.encrypt_client_secret("my-super-secret")
    assert encrypted != "my-super-secret"
    assert sso.decrypt_client_secret(encrypted) == "my-super-secret"


@pytest.mark.parametrize("issuer", [
    "http://idp.example.com",
    "https://idp.example.com:8443",
    "https://user:pass@idp.example.com",
    "https://idp.example.com?tenant=other",
    "https://idp.example.com#fragment",
])
async def test_issuer_requires_clean_public_https(issuer):
    with pytest.raises(UnsafeEndpointError):
        await sso.validate_issuer_url(issuer)


@pytest.mark.parametrize("issuer", [
    "https://localhost",
    "https://127.0.0.1",
    "https://10.0.0.1",
    "https://169.254.169.254",
    "https://224.0.0.1",
    "https://192.0.2.1",
    "https://[fe80::1]",
])
async def test_issuer_rejects_non_public_addresses(issuer):
    with pytest.raises(UnsafeEndpointError):
        await sso.validate_issuer_url(issuer)


async def test_issuer_rejects_mixed_public_and_private_dns_answers(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443)),
        ],
    )
    with pytest.raises(UnsafeEndpointError):
        await sso.validate_issuer_url(ISSUER)


async def test_fetch_discovery_uses_pinned_transport_and_validates_document(public_dns):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=DISCOVERY)

    document = await sso.fetch_discovery_document(ISSUER, transport=httpx.MockTransport(handler))

    assert document == DISCOVERY
    assert len(seen) == 1
    assert seen[0].url.host == "93.184.216.34"
    assert seen[0].headers["host"] == "idp.example.com"


async def test_discovery_redirect_is_rejected(public_dns):
    document = await sso.fetch_discovery_document(
        ISSUER,
        transport=httpx.MockTransport(lambda _request: httpx.Response(302, headers={"location": "https://evil.example"})),
    )
    assert document is None


async def test_discovery_blocks_dns_rebinding_before_connect(monkeypatch):
    calls = 0
    requested = False

    async def rebinding_resolver(*_args):
        nonlocal calls
        calls += 1
        if calls == 1:
            return (ipaddress.ip_address("93.184.216.34"),)
        raise UnsafeEndpointError("The endpoint must resolve only to public IP addresses.")

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal requested
        requested = True
        return httpx.Response(200, json=DISCOVERY)

    monkeypatch.setattr(sso, "resolve_public_addresses", rebinding_resolver)
    assert await sso.fetch_discovery_document(ISSUER, transport=httpx.MockTransport(handler)) is None
    assert calls == 2
    assert requested is False


async def test_discovery_rejects_wrong_issuer(public_dns):
    document = await sso.fetch_discovery_document(
        ISSUER,
        transport=_transport({**DISCOVERY, "issuer": "https://other.example.com"}),
    )
    assert document is None


@pytest.mark.parametrize("field", ["authorization_endpoint", "token_endpoint", "jwks_uri"])
async def test_discovery_rejects_cross_origin_endpoints(field, public_dns):
    document = await sso.fetch_discovery_document(
        ISSUER,
        transport=_transport({**DISCOVERY, field: "https://169.254.169.254/latest"}),
    )
    assert document is None


async def test_discovery_response_size_is_capped(public_dns):
    document = await sso.fetch_discovery_document(
        ISSUER,
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, content=b"x" * (sso._MAX_DISCOVERY_BYTES + 1)),
        ),
    )
    assert document is None


async def test_discovery_retries_transport_failures(public_dns, monkeypatch):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("temporary", request=request)
        return httpx.Response(200, json=DISCOVERY)

    async def no_sleep(*_args):
        return None

    monkeypatch.setattr(sso.asyncio, "sleep", no_sleep)
    document = await sso.fetch_discovery_document(ISSUER, transport=httpx.MockTransport(handler))
    assert document == DISCOVERY
    assert calls == 2


async def test_jwks_fetch_revalidates_and_pins_destination(public_dns):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(host=request.headers["host"], sni=request.extensions["sni_hostname"])
        return httpx.Response(200, json={"keys": []})

    payload = await sso.fetch_jwks(
        ISSUER,
        f"{ISSUER}/jwks",
        transport=httpx.MockTransport(handler),
    )
    assert payload == {"keys": []}
    assert seen == {"host": "idp.example.com", "sni": "idp.example.com"}


async def test_jwks_cross_origin_is_rejected(public_dns):
    payload = await sso.fetch_jwks(
        ISSUER,
        "https://169.254.169.254/latest",
        transport=_transport({"keys": []}),
    )
    assert payload is None
