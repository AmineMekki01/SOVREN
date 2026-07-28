"""Tests for the Slack Events API webhook endpoint."""

import hashlib
import hmac
import json
import time
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet

from app.core.config import settings

pytestmark = pytest.mark.asyncio


def _sign(secret: str, timestamp: str, body: bytes) -> dict[str, str]:
    base = f"v0:{timestamp}:{body.decode()}".encode()
    sig = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return {"X-Slack-Request-Timestamp": timestamp, "X-Slack-Signature": sig}


async def _create_slack_connector(client, admin_headers, team_id="T0123", signing_secret="signing-secret", slug="slack-main"):
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={
            "slug": f"{slug}-secret",
            "name": "Slack Secret",
            "secret_type": "slack",
            "credentials": {"bot_token": "xoxb-test", "signing_secret": signing_secret},
        },
    )
    assert res.status_code == 201, res.text
    secret_id = res.json()["id"]

    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": "Slack Workspace",
            "connector_type": "slack",
            "secret_id": secret_id,
            "config": {"team_id": team_id},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_url_verification_echoes_challenge(client):
    res = await client.post("/api/integrations/slack/events", json={"type": "url_verification", "challenge": "abc123"})
    assert res.status_code == 200
    assert res.json() == {"challenge": "abc123"}


async def test_unknown_team_id_returns_200_without_dispatch(client):
    body = {"type": "event_callback", "team_id": "T-UNKNOWN", "event": {"type": "app_mention"}}
    res = await client.post("/api/integrations/slack/events", json=body)
    assert res.status_code == 200


async def test_bad_signature_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _create_slack_connector(client, admin_headers, team_id="T-BADSIG")

    body = {"type": "event_callback", "team_id": "T-BADSIG", "event": {"type": "app_mention"}}
    raw = json.dumps(body).encode()
    headers = {"X-Slack-Request-Timestamp": str(int(time.time())), "X-Slack-Signature": "v0=deadbeef"}

    res = await client.post("/api/integrations/slack/events", content=raw, headers={**headers, "Content-Type": "application/json"})
    assert res.status_code == 401


async def test_valid_app_mention_dispatches_task(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _create_slack_connector(client, admin_headers, team_id="T-VALID", signing_secret="the-secret")

    body = {
        "type": "event_callback",
        "team_id": "T-VALID",
        "event": {"type": "app_mention", "channel": "C1", "user": "U1", "text": "hi", "ts": "1.1"},
    }
    raw = json.dumps(body).encode()
    ts = str(int(time.time()))
    headers = _sign("the-secret", ts, raw)
    headers["Content-Type"] = "application/json"

    with patch("app.domains.integrations.tasks.slack.handle_slack_mention") as mock_task:
        mock_task.delay = MagicMock()
        res = await client.post("/api/integrations/slack/events", content=raw, headers=headers)
        assert res.status_code == 200
        mock_task.delay.assert_called_once()
        _, kwargs = mock_task.delay.call_args
        assert kwargs["connector_id"] == connector["id"]
        assert kwargs["event"]["text"] == "hi"


async def test_retry_delivery_not_redispatched(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_slack_connector(client, admin_headers, team_id="T-RETRY", signing_secret="the-secret")

    body = {
        "type": "event_callback",
        "team_id": "T-RETRY",
        "event": {"type": "app_mention", "channel": "C1", "user": "U1", "text": "hi", "ts": "1.1"},
    }
    raw = json.dumps(body).encode()
    ts = str(int(time.time()))
    headers = _sign("the-secret", ts, raw)
    headers["Content-Type"] = "application/json"
    headers["X-Slack-Retry-Num"] = "1"

    with patch("app.domains.integrations.tasks.slack.handle_slack_mention") as mock_task:
        mock_task.delay = MagicMock()
        res = await client.post("/api/integrations/slack/events", content=raw, headers=headers)
        assert res.status_code == 200
        mock_task.delay.assert_not_called()
