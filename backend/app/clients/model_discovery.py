"""Read bounded model inventories from the deployment's configured API providers."""
import asyncio
import json
import re

import httpx
from fastapi import HTTPException

from app.core.config import settings

PROVIDER_ENDPOINTS = {
    "openai": {"key": "openai_api_key", "url": "https://api.openai.com/v1/models"},
    "anthropic": {"key": "anthropic_api_key", "url": "https://api.anthropic.com/v1/models"},
    "mistral": {"key": "mistral_api_key", "url": "https://api.eu.mistral.ai/v1/models"},
    "scaleway": {"key": "scw_secret_key", "url": "https://api.scaleway.ai/v1/models"},
}
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")


async def provider_models(provider):
    """Return at most 2,000 IDs/labels in 30 seconds, or a sanitized discovery error."""
    definition = PROVIDER_ENDPOINTS[provider]
    key = getattr(settings, definition["key"], "")
    if not key:
        raise HTTPException(422, "This provider has no configured credential.")
    headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if provider == "anthropic"
               else {"Authorization": f"Bearer {key}"})
    found, cursor, cursors = {}, None, set()
    try:
        async with asyncio.timeout(30), httpx.AsyncClient(
            timeout=httpx.Timeout(10, connect=5), trust_env=False, follow_redirects=False,
        ) as client:
            for _ in range(10):
                params = {"limit": 1000} if provider == "anthropic" else {}
                if cursor:
                    params["after_id"] = cursor
                async with client.stream("GET", definition["url"], headers=headers, params=params) as response:
                    if response.status_code != 200:
                        raise HTTPException(502, f"Provider discovery failed (HTTP {response.status_code}). Existing models are unchanged.")
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 2_000_000:
                            raise HTTPException(502, "Provider model list exceeds the discovery limit.")
                body = json.loads(raw)
                rows = body.get("data") if isinstance(body, dict) else body
                if not isinstance(rows, list):
                    raise HTTPException(502, "Provider returned an invalid model list.")
                for row in rows:
                    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not _MODEL_ID.fullmatch(row["id"]):
                        raise HTTPException(502, "Provider returned an invalid model identifier.")
                    found[row["id"]] = str(row.get("display_name") or row.get("name") or row["id"])[:200]
                    if len(found) > 2000:
                        raise HTTPException(502, "Provider model list exceeds 2,000 entries.")
                more = isinstance(body, dict) and body.get("has_more") is True
                if not more:
                    return found
                cursor = body.get("last_id")
                if provider != "anthropic" or not isinstance(cursor, str) or not _MODEL_ID.fullmatch(cursor) or cursor in cursors:
                    raise HTTPException(502, "Provider returned unsupported or invalid pagination.")
                cursors.add(cursor)
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError) as exc:
        raise HTTPException(502, "Provider discovery is unavailable or returned invalid JSON. Existing models are unchanged.") from exc
    raise HTTPException(502, "Provider pagination exceeds the discovery limit.")
