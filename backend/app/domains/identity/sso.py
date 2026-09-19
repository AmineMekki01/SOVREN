"""SSO service for tenant SSO configuration and safe OIDC discovery."""

import asyncio
import json
import logging
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.encryption import EncryptionService
from app.core.public_https import (
    PublicHTTPSAsyncTransport,
    UnsafeEndpointError,
    resolve_public_addresses,
)

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
_MAX_DISCOVERY_BYTES = 1_048_576
_MAX_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.5


def encrypt_client_secret(secret: str) -> str:
    return EncryptionService().encrypt(secret)


def decrypt_client_secret(encrypted: str) -> str:
    return EncryptionService().decrypt(encrypted)


def _normalise_public_https_url(value: str) -> str:
    """Return a canonical public-HTTPS URL shape, without resolving it yet."""
    raw = value.strip()
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeEndpointError("The identity provider URL has an invalid port.") from exc

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or port not in (None, 443)
    ):
        raise UnsafeEndpointError("The identity provider URL must be public HTTPS on port 443.")

    hostname = parsed.hostname.rstrip(".").lower()
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    return urlunsplit(("https", netloc, parsed.path or "", "", ""))


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    assert parsed.hostname is not None
    return parsed.scheme, parsed.hostname.rstrip(".").lower(), parsed.port or 443


async def validate_issuer_url(issuer_url: str) -> str:
    """Validate a tenant-configured OIDC issuer before it is persisted or used."""
    normalised = _normalise_public_https_url(issuer_url).rstrip("/")
    hostname = urlsplit(normalised).hostname
    assert hostname is not None
    await resolve_public_addresses(hostname, 443)
    return normalised


async def validate_discovery_endpoint(endpoint_url: str, issuer_url: str) -> str:
    """Validate an endpoint learned from OIDC discovery.

    This application has no provider-specific cross-origin allow-list. Token
    and JWKS requests therefore remain on the configured issuer origin.
    """
    endpoint = _normalise_public_https_url(endpoint_url)
    issuer = _normalise_public_https_url(issuer_url).rstrip("/")
    if _origin(endpoint) != _origin(issuer):
        raise UnsafeEndpointError("OIDC endpoints must remain on the configured issuer origin.")
    hostname = urlsplit(endpoint).hostname
    assert hostname is not None
    await resolve_public_addresses(hostname, 443)
    return endpoint


async def validate_discovery_document(document: object, issuer_url: str) -> dict[str, str]:
    """Validate the discovery issuer and all endpoints used by this service."""
    if not isinstance(document, dict):
        raise UnsafeEndpointError("The OIDC discovery document is invalid.")

    issuer = await validate_issuer_url(issuer_url)
    advertised_issuer = document.get("issuer")
    if not isinstance(advertised_issuer, str) or _normalise_public_https_url(advertised_issuer).rstrip("/") != issuer:
        raise UnsafeEndpointError("The OIDC discovery issuer does not match the configured issuer.")

    validated: dict[str, str] = {"issuer": issuer}
    for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        endpoint = document.get(field)
        if not isinstance(endpoint, str):
            raise UnsafeEndpointError("The OIDC discovery document is missing a required endpoint.")
        validated[field] = await validate_discovery_endpoint(endpoint, issuer)
    return validated


async def _read_limited(response: httpx.Response, limit: int) -> bytes:
    content = bytearray()
    async for chunk in response.aiter_bytes():
        content.extend(chunk)
        if len(content) > limit:
            raise UnsafeEndpointError("The identity provider response is too large.")
    return bytes(content)


async def fetch_discovery_document(
    issuer_url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, str] | None:
    """Fetch and validate OIDC discovery through the pinned HTTPS transport.

    Redirects are deliberately not followed. The transport resolves only
    public addresses immediately before it opens the socket and pins the
    connection to that address while retaining the URL hostname for TLS.
    """
    try:
        issuer = await validate_issuer_url(issuer_url)
    except UnsafeEndpointError:
        return None

    hostname = urlsplit(issuer).hostname
    assert hostname is not None
    discovery_url = f"{issuer}/.well-known/openid-configuration"
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT,
                follow_redirects=False,
                transport=PublicHTTPSAsyncTransport(
                    hostname, resolver=resolve_public_addresses, transport=transport,
                ),
            ) as client:
                async with client.stream("GET", discovery_url) as response:
                    if response.is_redirect or response.status_code >= 400:
                        return None
                    payload = json.loads((await _read_limited(response, _MAX_DISCOVERY_BYTES)).decode("utf-8"))
            return await validate_discovery_document(payload, issuer)
        except httpx.TransportError:
            if attempt == _MAX_ATTEMPTS:
                logger.warning("OIDC discovery transport request failed after retries")
                return None
            logger.warning("OIDC discovery transport request failed; retrying (%d/%d)", attempt, _MAX_ATTEMPTS)
            await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)
        except (UnicodeDecodeError, json.JSONDecodeError, UnsafeEndpointError):
            return None
        except Exception:
            logger.exception("OIDC discovery request failed")
            return None
    return None


async def fetch_jwks(
    issuer_url: str,
    jwks_uri: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict | None:
    """Fetch a validated JWKS endpoint using the same pinned transport."""
    try:
        issuer = await validate_issuer_url(issuer_url)
        endpoint = await validate_discovery_endpoint(jwks_uri, issuer)
        hostname = urlsplit(issuer).hostname
        assert hostname is not None
        async with httpx.AsyncClient(
            timeout=_TIMEOUT,
            follow_redirects=False,
            transport=PublicHTTPSAsyncTransport(
                hostname, resolver=resolve_public_addresses, transport=transport,
            ),
        ) as client:
            async with client.stream("GET", endpoint) as response:
                if response.is_redirect or response.status_code >= 400:
                    return None
                payload = json.loads((await _read_limited(response, _MAX_DISCOVERY_BYTES)).decode("utf-8"))
        return payload if isinstance(payload, dict) and isinstance(payload.get("keys"), list) else None
    except (httpx.HTTPError, UnicodeDecodeError, json.JSONDecodeError, UnsafeEndpointError):
        return None
