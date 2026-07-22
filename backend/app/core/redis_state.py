"""Redis state storage for SSO flows."""
import json

from app.core.config import settings


def _new_redis_client():
    """A fresh client per call, deliberately not a cached singleton: this
    module is used at most twice per real request (once at /login, once at
    /callback), and a cached connection tied to one event loop breaks the
    moment a different event loop calls back into it (observed directly in
    this project's own test suite, where pytest-asyncio gives each test
    function its own loop)."""
    import redis.asyncio as aioredis

    return aioredis.from_url(settings.redis_url)


async def store_sso_state(state: str, *, nonce: str, code_verifier: str, tenant_slug: str) -> None:
    value = json.dumps({"nonce": nonce, "code_verifier": code_verifier, "tenant_slug": tenant_slug})
    async with _new_redis_client() as client:
        await client.setex(f"sso_state:{state}", settings.sso_state_ttl_seconds, value)


async def pop_sso_state(state: str) -> dict | None:
    """Read and delete in one round trip's worth of intent -- a state must
    be usable exactly once, so a replayed callback with the same state
    must not succeed a second time."""
    key = f"sso_state:{state}"
    async with _new_redis_client() as client:
        raw = await client.get(key)
        if raw is None:
            return None
        await client.delete(key)
    return json.loads(raw)
