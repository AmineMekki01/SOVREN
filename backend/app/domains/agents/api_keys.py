"""Generation, hashing, and lookup for per-agent API keys.

The plaintext key is `sovren_sk_` + 32 random URL-safe chars. We store only
the SHA-256 hash so a DB leak doesn't expose usable keys. The prefix lets
TenantMiddleware distinguish an API key from a JWT without a DB lookup.
"""
import hashlib
import secrets

from app.models.agent_api_key import API_KEY_PREFIX


def generate_api_key() -> str:
    """Return a new plaintext API key. Show it to the user once."""
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def is_api_key(token: str) -> bool:
    return token.startswith(API_KEY_PREFIX)
