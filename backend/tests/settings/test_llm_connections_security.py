import ipaddress
import socket

import httpx
import pytest
from fastapi import HTTPException

from app.core.public_https import PublicHTTPSAsyncTransport, UnsafeEndpointError
from app.domains.settings.routers.llm_connections import parse_local_model_key, validate_endpoint


@pytest.mark.asyncio
async def test_endpoint_accepts_only_public_https_resolution(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))],
    )

    assert await validate_endpoint("https://models.example.com/v1/") == "https://models.example.com/v1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://models.example.com/v1",
        "https://user:password@models.example.com/v1",
        "https://models.example.com/v1?token=secret",
        "https://models.example.com:8443/v1",
    ],
)
async def test_endpoint_rejects_insecure_or_credential_bearing_urls(url):
    with pytest.raises(HTTPException) as error:
        await validate_endpoint(url)
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_endpoint_rejects_private_address_resolution(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 443))],
    )

    with pytest.raises(HTTPException) as error:
        await validate_endpoint("https://models.example.com/v1")
    assert "public network addresses" in error.value.detail


@pytest.mark.asyncio
async def test_local_bridge_is_rejected():
    with pytest.raises(HTTPException) as error:
        await validate_endpoint("http://ollama-bridge:8000/v1")
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_transport_connects_to_validated_ip_with_original_host_and_sni():
    seen: dict[str, object] = {}

    async def resolve(hostname: str, port: int):
        assert (hostname, port) == ("models.example.com", 443)
        return (ipaddress.ip_address("8.8.8.8"),)

    async def handle(request: httpx.Request) -> httpx.Response:
        seen.update(
            url=str(request.url),
            host=request.headers["host"],
            sni=request.extensions["sni_hostname"],
        )
        return httpx.Response(200, json={"data": []})

    transport = PublicHTTPSAsyncTransport(
        "models.example.com",
        resolver=resolve,
        transport=httpx.MockTransport(handle),
    )
    async with httpx.AsyncClient(transport=transport) as client:
        response = await client.get("https://models.example.com/v1/models")

    assert response.status_code == 200
    assert seen == {
        "url": "https://8.8.8.8/v1/models",
        "host": "models.example.com",
        "sni": "models.example.com",
    }


@pytest.mark.asyncio
async def test_transport_rechecks_dns_and_blocks_rebinding_to_private_ip():
    calls = 0

    async def resolve(hostname: str, port: int):
        nonlocal calls
        calls += 1
        if calls == 1:
            return (ipaddress.ip_address("8.8.8.8"),)
        raise UnsafeEndpointError("The endpoint must resolve only to public IP addresses.")

    transport = PublicHTTPSAsyncTransport(
        "models.example.com",
        resolver=resolve,
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )
    async with httpx.AsyncClient(transport=transport) as client:
        assert (await client.get("https://models.example.com/v1/models")).status_code == 200
        with pytest.raises(UnsafeEndpointError, match="public IP"):
            await client.get("https://models.example.com/v1/models")


@pytest.mark.asyncio
async def test_transport_rejects_requests_to_a_different_origin():
    transport = PublicHTTPSAsyncTransport(
        "models.example.com",
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(UnsafeEndpointError, match="configured public HTTPS origin"):
            await client.get("https://other.example.com/v1/models")


def test_local_model_key_rejects_malformed_ids():
    assert parse_local_model_key("local:not-a-uuid") is None
