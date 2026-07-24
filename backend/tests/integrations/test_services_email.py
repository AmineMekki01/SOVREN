"""Tests for the transactional email service (app.integrations.email)."""

import pytest

from app.integrations import email

pytestmark = pytest.mark.asyncio


async def test_send_user_invite_calls_send_with_the_invite_link(monkeypatch):
    captured = {}

    async def fake_send(**kwargs):
        captured.update(kwargs)
        return True

    monkeypatch.setattr(email, "_send", fake_send)

    result = await email.send_user_invite(
        to_email="new-teammate@example.com",
        invite_url="https://app.example.com/accept-invite?token=abc123",
        inviter_email="admin@example.com",
    )

    assert result is True
    assert captured["to_email"] == "new-teammate@example.com"
    assert "https://app.example.com/accept-invite?token=abc123" in captured["html_body"]
    assert "https://app.example.com/accept-invite?token=abc123" in captured["text_body"]
    assert "admin@example.com" in captured["text_body"]


def test_is_configured_does_not_raise_when_unconfigured(monkeypatch):
    """Regression: Settings didn't declare these fields at all, so
    is_configured() raised AttributeError on first call instead of
    returning False -- every email send-path crashed immediately."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "scw_tem_secret_key", "")
    monkeypatch.setattr(settings, "scw_project_id", "")
    monkeypatch.setattr(settings, "email_from", "")

    assert email.is_configured() is False


def test_is_configured_true_when_all_set(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "scw_tem_secret_key", "test-secret")
    monkeypatch.setattr(settings, "scw_project_id", "test-project-id")
    monkeypatch.setattr(settings, "email_from", "noreply@mail.sovren.fr")

    assert email.is_configured() is True


async def test_send_posts_to_scaleway_tem_with_expected_shape(monkeypatch, real_send):
    from app.core.config import settings

    monkeypatch.setattr(settings, "scw_tem_secret_key", "test-secret")
    monkeypatch.setattr(settings, "scw_project_id", "test-project-id")
    monkeypatch.setattr(settings, "email_from", "noreply@mail.sovren.fr")
    monkeypatch.setattr(settings, "email_from_name", "Sovren")

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, json, headers):
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(email.httpx, "AsyncClient", FakeAsyncClient)

    result = await email._send(
        to_email="someone@example.com",
        to_name="Someone",
        subject="Hello",
        html_body="<p>Hi</p>",
        text_body="Hi",
        reply_to="reply@example.com",
    )

    assert result is True
    assert captured["url"] == (
        "https://api.scaleway.com/transactional-email/v1alpha1/regions/fr-par/emails"
    )
    assert captured["headers"]["X-Auth-Token"] == "test-secret"
    body = captured["json"]
    assert body["project_id"] == "test-project-id"
    assert body["from"] == {"name": "Sovren", "email": "noreply@mail.sovren.fr"}
    assert body["to"] == [{"name": "Someone", "email": "someone@example.com"}]
    assert body["subject"] == "Hello"
    assert body["html"] == "<p>Hi</p>"
    assert body["text"] == "Hi"
    assert body["additional_headers"] == [{"key": "Reply-To", "value": "reply@example.com"}]
