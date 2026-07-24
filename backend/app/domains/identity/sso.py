"""SSO service for tenant SSO configuration"""
import asyncio
import logging

import httpx

from app.core.encryption import EncryptionService

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0
_MAX_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.5


def encrypt_client_secret(secret: str) -> str:
    return EncryptionService().encrypt(secret)


def decrypt_client_secret(encrypted: str) -> str:
    return EncryptionService().decrypt(encrypted)


async def fetch_discovery_document(issuer_url: str) -> dict | None:
    """Fetch {issuer_url}/.well-known/openid-configuration. None on any
    failure -- callers (the test-connection endpoint, the login/callback
    flow) decide how to surface that, this never raises.

    Retries transport-level errors (DNS blips, dropped connections) a couple
    of times with a short backoff -- these are transient and unrelated to
    whether the issuer config is actually correct. An HTTP error status or
    malformed body from a server that did respond is not retried, since the
    problem there is the config itself, not the network.
    """
    url = f"{issuer_url.rstrip('/')}/.well-known/openid-configuration"
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.get(url)
                resp.raise_for_status()
            return resp.json()
        except httpx.TransportError:
            if attempt == _MAX_ATTEMPTS:
                logger.exception("Failed to fetch OIDC discovery document from %s", url)
                return None
            logger.warning(
                "Transient error fetching OIDC discovery document from %s (attempt %d/%d), retrying",
                url, attempt, _MAX_ATTEMPTS,
            )
            await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)
        except Exception:
            logger.exception("Failed to fetch OIDC discovery document from %s", url)
            return None
    return None
