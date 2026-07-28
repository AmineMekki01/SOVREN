"""Tests for the /agents slash command: lists the agents the invoking user
has access to, so they know what to @mention. No modal, just an ephemeral
reply."""

import hashlib
import hmac
import time
import uuid
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import pytest
from cryptography.fernet import Fernet

from app.core.config import settings
from app.core.security import hash_password
from app.models.agent_settings import AgentSettings
from app.models.user import User

pytestmark = pytest.mark.asyncio


def _sign(secret: str, timestamp: str, body: bytes) -> dict[str, str]:
    base = f"v0:{timestamp}:{body.decode()}".encode()
    sig = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return {"X-Slack-Request-Timestamp": timestamp, "X-Slack-Signature": sig}


def _form_body(fields: dict) -> bytes:
    return urlencode(fields).encode()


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


async def _seed_slack_user(session_factory, email="slackuser@example.com"):
    async with session_factory() as session:
        user = User(email=email, password_hash=hash_password("password123"))
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def _seed_agent(session_factory, slug="finance_assistant-1", name="Finance Assistant", is_published=True, visibility="all"):
    async with session_factory() as session:
        agent = AgentSettings(
            id=uuid.uuid4(), slug=slug, name=name,
            is_published=is_published, visibility=visibility,
        )
        session.add(agent)
        await session.commit()
        return agent


async def test_agents_unknown_team_returns_200(client):
    body = _form_body({"team_id": "T-UNKNOWN", "command": "/agents", "user_id": "U1"})
    res = await client.post(
        "/api/integrations/slack/commands", content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert res.status_code == 200


async def test_agents_bad_signature_rejected(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_slack_connector(client, admin_headers, team_id="T-AGENTS-BADSIG")

    body = _form_body({"team_id": "T-AGENTS-BADSIG", "command": "/agents", "user_id": "U1"})
    headers = {"X-Slack-Request-Timestamp": str(int(time.time())), "X-Slack-Signature": "v0=deadbeef",
               "Content-Type": "application/x-www-form-urlencoded"}
    res = await client.post("/api/integrations/slack/commands", content=body, headers=headers)
    assert res.status_code == 401


async def test_agents_unknown_user_gets_ephemeral_reply(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_slack_connector(client, admin_headers, team_id="T-AGENTS-NOUSER", signing_secret="sig")

    body = _form_body({"team_id": "T-AGENTS-NOUSER", "command": "/agents", "user_id": "U1"})
    headers = _sign("sig", str(int(time.time())), body)
    headers["Content-Type"] = "application/x-www-form-urlencoded"

    with patch("app.domains.integrations.routers.slack.SlackService") as mock_cls:
        mock_slack = mock_cls.return_value
        mock_slack.get_user_email = AsyncMock(return_value="nobody@nowhere.com")

        res = await client.post("/api/integrations/slack/commands", content=body, headers=headers)
        assert res.status_code == 200
        assert res.json()["response_type"] == "ephemeral"
        assert "couldn't find" in res.json()["text"]


async def test_agents_lists_only_visible_agents(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_slack_connector(client, admin_headers, team_id="T-AGENTS-OK", signing_secret="sig")
    await _seed_slack_user(session_factory, email="alice@example.com")
    await _seed_agent(session_factory, slug="finance_assistant-1", name="Finance Assistant", is_published=True)
    await _seed_agent(session_factory, slug="unpublished-agent", name="Hidden Agent", is_published=False)

    body = _form_body({"team_id": "T-AGENTS-OK", "command": "/agents", "user_id": "U1"})
    headers = _sign("sig", str(int(time.time())), body)
    headers["Content-Type"] = "application/x-www-form-urlencoded"

    with patch("app.domains.integrations.routers.slack.SlackService") as mock_cls:
        mock_slack = mock_cls.return_value
        mock_slack.get_user_email = AsyncMock(return_value="alice@example.com")

        res = await client.post("/api/integrations/slack/commands", content=body, headers=headers)
        assert res.status_code == 200
        text = res.json()["text"]
        assert "@finance_assistant-1" in text
        assert "Finance Assistant" in text
        assert "unpublished-agent" not in text
        assert "Hidden Agent" not in text


async def test_agents_no_accessible_agents_gets_ephemeral_reply(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_slack_connector(client, admin_headers, team_id="T-AGENTS-NOACCESS", signing_secret="sig")
    await _seed_slack_user(session_factory, email="bob@example.com")

    body = _form_body({"team_id": "T-AGENTS-NOACCESS", "command": "/agents", "user_id": "U1"})
    headers = _sign("sig", str(int(time.time())), body)
    headers["Content-Type"] = "application/x-www-form-urlencoded"

    with patch("app.domains.integrations.routers.slack.SlackService") as mock_cls:
        mock_slack = mock_cls.return_value
        mock_slack.get_user_email = AsyncMock(return_value="bob@example.com")

        res = await client.post("/api/integrations/slack/commands", content=body, headers=headers)
        assert res.status_code == 200
        assert "don't have access to any agents" in res.json()["text"]
