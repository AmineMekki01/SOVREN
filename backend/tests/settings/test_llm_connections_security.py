import socket

import pytest
from fastapi import HTTPException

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
    assert "public IP" in error.value.detail


@pytest.mark.asyncio
async def test_local_bridge_is_rejected():
    with pytest.raises(HTTPException) as error:
        await validate_endpoint("http://ollama-bridge:8000/v1")
    assert error.value.status_code == 422


def test_local_model_key_rejects_malformed_ids():
    assert parse_local_model_key("local:not-a-uuid") is None
