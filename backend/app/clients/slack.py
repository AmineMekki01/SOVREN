"""Slack Web API client + request signature verification for the Slack integration."""

import hashlib
import hmac
import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_SIGNATURE_MAX_AGE_SECONDS = 60 * 5
_SLACK_REQUEST_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0)


def verify_slack_signature(
    signing_secret: str,
    body: bytes,
    timestamp: str | None,
    signature: str | None,
) -> bool:
    """Verify a Slack Events API request per Slack's signing-secret scheme.

    Rejects requests with a timestamp older than 5 minutes to guard against
    replay of a captured request, per Slack's own recommendation.
    """
    if not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - ts) > _SIGNATURE_MAX_AGE_SECONDS:
        return False

    base = f"v0:{timestamp}:{body.decode('utf-8')}".encode("utf-8")
    digest = hmac.new(signing_secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
    expected = f"v0={digest}"
    return hmac.compare_digest(expected, signature)


class SlackService:
    """Thin wrapper around the subset of the Slack Web API the integration needs."""

    def __init__(self, bot_token: str):
        self.bot_token = bot_token

    async def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        url = f"https://slack.com/api/{path}"
        headers = {"Authorization": f"Bearer {self.bot_token}"}
        async with httpx.AsyncClient(timeout=_SLACK_REQUEST_TIMEOUT) as client:
            resp = await client.request(method, url, headers=headers, **kwargs)
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                logger.error("Slack API error: %s -> %s", path, data.get("error"))
                raise ValueError(f"Slack API error ({path}): {data.get('error')}")
            return data

    async def test_auth(self) -> dict[str, Any]:
        """Verify the bot token actually authenticates -- the cheapest
        possible authenticated call, used to confirm credentials work
        rather than just that the required fields are present."""
        return await self._request("POST", "auth.test")

    async def post_message(self, channel: str, text: str, thread_ts: str | None = None) -> dict[str, Any]:
        """Post a new message, returning the response (use `ts` to edit it later)."""
        payload: dict[str, Any] = {"channel": channel, "text": text}
        if thread_ts:
            payload["thread_ts"] = thread_ts
        return await self._request("POST", "chat.postMessage", json=payload)

    async def update_message(self, channel: str, ts: str, text: str) -> dict[str, Any]:
        """Edit a previously posted message in place."""
        return await self._request("POST", "chat.update", json={"channel": channel, "ts": ts, "text": text})

    async def get_thread_replies(self, channel: str, thread_ts: str, limit: int = 50) -> list[dict[str, Any]]:
        """Fetch all messages in a thread (oldest first), capped at `limit`."""
        data = await self._request(
            "GET", "conversations.replies", params={"channel": channel, "ts": thread_ts, "limit": limit}
        )
        return data.get("messages", [])

    async def get_user_email(self, user_id: str) -> str | None:
        """Resolve a Slack user id to their profile email, if visible to the bot."""
        data = await self._request("GET", "users.info", params={"user": user_id})
        return (data.get("user") or {}).get("profile", {}).get("email")

    async def get_user_display_name(self, user_id: str) -> str:
        """Resolve a Slack user id to a display name, for building thread transcripts."""
        try:
            data = await self._request("GET", "users.info", params={"user": user_id})
            profile = (data.get("user") or {}).get("profile", {})
            return profile.get("display_name") or profile.get("real_name") or user_id
        except Exception:
            return user_id
