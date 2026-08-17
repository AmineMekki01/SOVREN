"""Tests for the Slack Web API client and request signature verification."""

import hashlib
import hmac
import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.integrations.slack import SlackService, verify_slack_signature


def _sign(secret: str, timestamp: str, body: bytes) -> str:
    base = f"v0:{timestamp}:{body.decode()}".encode()
    return "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()


def test_verify_slack_signature_valid():
    secret = "shhh"
    body = b'{"type":"event_callback"}'
    ts = str(int(time.time()))
    sig = _sign(secret, ts, body)
    assert verify_slack_signature(secret, body, ts, sig) is True


def test_verify_slack_signature_wrong_secret():
    body = b'{"type":"event_callback"}'
    ts = str(int(time.time()))
    sig = _sign("other-secret", ts, body)
    assert verify_slack_signature("shhh", body, ts, sig) is False


def test_verify_slack_signature_tampered_body():
    secret = "shhh"
    ts = str(int(time.time()))
    sig = _sign(secret, ts, b'{"type":"event_callback"}')
    assert verify_slack_signature(secret, b'{"type":"tampered"}', ts, sig) is False


def test_verify_slack_signature_expired_timestamp():
    secret = "shhh"
    body = b'{"type":"event_callback"}'
    old_ts = str(int(time.time()) - 60 * 10)
    sig = _sign(secret, old_ts, body)
    assert verify_slack_signature(secret, body, old_ts, sig) is False


def test_verify_slack_signature_missing_headers():
    assert verify_slack_signature("shhh", b"{}", None, None) is False
    assert verify_slack_signature("shhh", b"{}", "not-a-number", "v0=abc") is False


@pytest.mark.asyncio
async def test_slack_request_uses_an_explicit_timeout_not_httpxs_5s_default():
    """Same gap this session already fixed for Jira: httpx's own default
    (5s connect/read/write/pool) turns a slow-but-successful Slack API
    response into a spurious failure."""
    svc = SlackService(bot_token="xoxb-test")
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"ok": True}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        await svc._request("GET", "auth.test")

        _, kwargs = mock_client_cls.call_args
        timeout = kwargs.get("timeout")
        assert timeout is not None
        assert timeout != httpx.Timeout(timeout=5.0)


@pytest.mark.asyncio
async def test_slack_post_message_success():
    svc = SlackService(bot_token="xoxb-test")
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"ok": True, "ts": "123.456"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.post_message("C123", "hello", thread_ts="111.222")
        assert result["ts"] == "123.456"
        _, kwargs = mock_client.request.call_args
        assert kwargs["json"]["thread_ts"] == "111.222"


@pytest.mark.asyncio
async def test_slack_api_error_raises():
    svc = SlackService(bot_token="xoxb-test")
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"ok": False, "error": "channel_not_found"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        with pytest.raises(ValueError, match="channel_not_found"):
            await svc.post_message("C123", "hello")


@pytest.mark.asyncio
async def test_slack_get_user_email():
    svc = SlackService(bot_token="xoxb-test")
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"ok": True, "user": {"profile": {"email": "a@b.com"}}}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        email = await svc.get_user_email("U123")
        assert email == "a@b.com"
