"""Unit tests for the send_email tool and its plain-email integration helper."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.domains.agents.tools.email import send_email


def _call(**overrides):
    args = {"to": "client@example.com", "subject": "Q3 report", "body": "See attached."}
    args.update(overrides)
    return send_email.ainvoke(args)


@pytest.mark.asyncio
async def test_send_email_rejects_an_invalid_recipient():
    mock_send = AsyncMock(return_value=True)
    with patch("app.domains.agents.tools.email.send_plain_email", mock_send):
        result = json.loads(await _call(to="not-an-email"))

    assert result == {"sent": False, "error": "invalid_recipient"}
    mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_send_email_rejects_empty_subject_or_body():
    result = json.loads(await _call(subject="   "))
    assert result == {"sent": False, "error": "empty_subject_or_body"}
    result = json.loads(await _call(body=""))
    assert result == {"sent": False, "error": "empty_subject_or_body"}


@pytest.mark.asyncio
async def test_send_email_rejects_oversized_content():
    result = json.loads(await _call(body="x" * 50_001))
    assert result == {"sent": False, "error": "content_too_large"}


@pytest.mark.asyncio
async def test_send_email_reports_unconfigured_mailer_without_calling_it():
    mock_send = AsyncMock(return_value=True)
    with patch("app.domains.agents.tools.email.is_configured", return_value=False), \
         patch("app.domains.agents.tools.email.send_plain_email", mock_send):
        result = json.loads(await _call())

    assert result == {"sent": False, "error": "email_not_configured"}
    mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_send_email_returns_sent_true_and_maps_arguments():
    mock_send = AsyncMock(return_value=True)
    with patch("app.domains.agents.tools.email.is_configured", return_value=True), \
         patch("app.domains.agents.tools.email.send_plain_email", mock_send):
        result = json.loads(await _call(to_name="Client Team"))

    assert result == {"sent": True}
    mock_send.assert_awaited_once_with(
        to_email="client@example.com",
        to_name="Client Team",
        subject="Q3 report",
        body_text="See attached.",
    )


@pytest.mark.asyncio
async def test_send_email_surfaces_provider_rejection_as_structured_error():
    mock_send = AsyncMock(return_value=False)
    with patch("app.domains.agents.tools.email.is_configured", return_value=True), \
         patch("app.domains.agents.tools.email.send_plain_email", mock_send):
        result = json.loads(await _call())

    assert result == {"sent": False, "error": "provider_rejected"}


@pytest.mark.asyncio
async def test_send_plain_email_escapes_html_in_the_body():
    from app.integrations import email as email_module

    mock_send = AsyncMock(return_value=True)
    with patch.object(email_module, "_send", mock_send):
        sent = await email_module.send_plain_email(
            to_email="a@b.com", subject="s", body_text="<script>alert(1)</script>",
        )

    assert sent is True
    kwargs = mock_send.call_args.kwargs
    assert "<script>" not in kwargs["html_body"]
    assert "&lt;script&gt;" in kwargs["html_body"]
    assert kwargs["text_body"] == "<script>alert(1)</script>"


@pytest.mark.asyncio
async def test_send_via_connector_resolves_and_sends_with_tenant_smtp():
    from app.domains.agents.tools.email import send_via_smtp_connector

    connector = MagicMock()
    mock_lookup = AsyncMock(return_value=connector)
    mock_send = AsyncMock(return_value=None)
    creds = {
        "host": "smtp.acme.com", "port": "587", "username": "acme",
        "password": "secret", "from_address": "reports@acme.com", "from_name": "Acme Reports",
    }
    with patch("app.domains.agents.tools.email._get_smtp_connector", mock_lookup), \
         patch("app.domains.agents.tools.email.get_connector_credentials", return_value=creds), \
         patch("app.domains.agents.tools.email.send_smtp_email", mock_send):
        result = json.loads(await send_via_smtp_connector("acme-mail", "client@x.com", "Report", "Body here"))

    assert result == {"sent": True}
    mock_lookup.assert_awaited_once_with("acme-mail")
    kwargs = mock_send.await_args.kwargs
    assert kwargs["host"] == "smtp.acme.com"
    assert kwargs["port"] == 587
    assert kwargs["from_address"] == "reports@acme.com"
    assert kwargs["to_email"] == "client@x.com"


@pytest.mark.asyncio
async def test_send_via_connector_reports_missing_connector():
    from app.domains.agents.tools.email import send_via_smtp_connector

    with patch("app.domains.agents.tools.email._get_smtp_connector", AsyncMock(return_value=None)):
        result = json.loads(await send_via_smtp_connector("gone", "client@x.com", "s", "b"))

    assert result == {"sent": False, "error": "connector_not_found"}


@pytest.mark.asyncio
async def test_send_via_connector_reports_incomplete_credentials():
    from app.domains.agents.tools.email import send_via_smtp_connector

    with patch("app.domains.agents.tools.email._get_smtp_connector", AsyncMock(return_value=MagicMock())), \
         patch("app.domains.agents.tools.email.get_connector_credentials", return_value={"host": "smtp.acme.com"}):
        result = json.loads(await send_via_smtp_connector("acme-mail", "client@x.com", "s", "b"))

    assert result == {"sent": False, "error": "connector_credentials_invalid"}


@pytest.mark.asyncio
async def test_send_via_connector_validates_recipient_before_any_lookup():
    from app.domains.agents.tools.email import send_via_smtp_connector

    mock_lookup = AsyncMock()
    with patch("app.domains.agents.tools.email._get_smtp_connector", mock_lookup):
        result = json.loads(await send_via_smtp_connector("acme-mail", "nope", "s", "b"))

    assert result == {"sent": False, "error": "invalid_recipient"}
    mock_lookup.assert_not_called()


@pytest.mark.asyncio
async def test_smtp_send_uses_starttls_and_login_on_submission_port():
    from app.integrations import smtp as smtp_module

    server = MagicMock()
    server_cm = MagicMock()
    server_cm.__enter__.return_value = server
    server_cm.__exit__.return_value = False
    with patch.object(smtp_module.smtplib, "SMTP", return_value=server_cm) as smtp_cls:
        err = await smtp_module.send_smtp_email(
            host="smtp.acme.com", port=587, username="u", password="p",
            from_address="a@acme.com", from_name="Acme",
            to_email="b@x.com", to_name=None,
            subject="Hi", body_text="hello", html_body="<div>hello</div>",
        )

    assert err is None
    smtp_cls.assert_called_once()
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("u", "p")
    server.send_message.assert_called_once()


@pytest.mark.asyncio
async def test_smtp_send_uses_implicit_ssl_on_port_465():
    from app.integrations import smtp as smtp_module

    server = MagicMock()
    server_cm = MagicMock()
    server_cm.__enter__.return_value = server
    server_cm.__exit__.return_value = False
    with patch.object(smtp_module.smtplib, "SMTP_SSL", return_value=server_cm) as ssl_cls, \
         patch.object(smtp_module.smtplib, "SMTP") as plain_cls:
        err = await smtp_module.send_smtp_email(
            host="smtp.acme.com", port=465, username=None, password=None,
            from_address="a@acme.com", from_name=None,
            to_email="b@x.com", to_name=None,
            subject="Hi", body_text="hello", html_body="<div>hello</div>",
        )

    assert err is None
    ssl_cls.assert_called_once()
    plain_cls.assert_not_called()
    server.starttls.assert_not_called()
    server.login.assert_not_called()
    server.send_message.assert_called_once()


@pytest.mark.asyncio
async def test_smtp_send_returns_provider_rejected_on_failure():
    from app.integrations import smtp as smtp_module

    with patch.object(smtp_module.smtplib, "SMTP", side_effect=OSError("connection refused")):
        err = await smtp_module.send_smtp_email(
            host="smtp.acme.com", port=587, username=None, password=None,
            from_address="a@acme.com", from_name=None,
            to_email="b@x.com", to_name=None,
            subject="Hi", body_text="hello", html_body="<div>hello</div>",
        )

    assert err == "provider_rejected"


@pytest.mark.asyncio
async def test_smtp_send_returns_auth_error_when_sender_refused():
    from app.integrations import smtp as smtp_module

    server = MagicMock()
    server.send_message.side_effect = smtp_module.smtplib.SMTPSenderRefused(530, b"Authentication Required", "a@acme.com")
    server_cm = MagicMock()
    server_cm.__enter__.return_value = server
    server_cm.__exit__.return_value = False
    with patch.object(smtp_module.smtplib, "SMTP", return_value=server_cm):
        err = await smtp_module.send_smtp_email(
            host="smtp.acme.com", port=587, username=None, password=None,
            from_address="a@acme.com", from_name=None,
            to_email="b@x.com", to_name=None,
            subject="Hi", body_text="hello", html_body="<div>hello</div>",
        )

    assert err == "smtp_auth_failed"
