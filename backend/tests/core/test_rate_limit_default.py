"""Endpoints without specific rate limits should fall back to the default limit."""
from unittest.mock import AsyncMock

from app.core.config import settings as app_settings


async def test_default_rate_limit_applies_to_an_unprotected_endpoint(client, auth_headers, monkeypatch):
    monkeypatch.setattr(app_settings, "rate_limit_default", "3/minute")

    for _ in range(3):
        res = await client.get("/api/agents", headers=auth_headers)
        assert res.status_code == 200

    res = await client.get("/api/agents", headers=auth_headers)
    assert res.status_code == 429


async def test_health_check_is_exempt_from_the_default_limit(client, monkeypatch):
    monkeypatch.setattr(app_settings, "rate_limit_default", "2/minute")
    monkeypatch.setattr(
        "app.api.health._check_db", AsyncMock(return_value={"status": "ok"})
    )
    monkeypatch.setattr(
        "app.api.health._check_qdrant",
        AsyncMock(return_value={"status": "ok", "collections": 1}),
    )
    monkeypatch.setattr(
        "app.api.health._check_redis", AsyncMock(return_value={"status": "ok"})
    )

    for _ in range(5):
        res = await client.get("/api/health")
        assert res.status_code in (200, 503)
