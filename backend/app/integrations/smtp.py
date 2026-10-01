"""Tenant-owned SMTP sending for connector-bound send_email workflow steps.

Unlike app.integrations.email (the platform's Scaleway TEM sender), this
delivers through a tenant-configured SMTP account so mail goes out under
the tenant's own sender identity. smtplib is synchronous, so the blocking
send is offloaded via asyncio.to_thread, matching the codebase convention
for non-async clients.
"""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 15.0
_SSL_PORT = 465


def _send_sync(
    *,
    host: str,
    port: int,
    username: str | None,
    password: str | None,
    from_address: str,
    from_name: str | None,
    to_email: str,
    to_name: str | None,
    subject: str,
    body_text: str,
    html_body: str,
) -> None:
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, from_address)) if from_name else from_address
    msg["To"] = formataddr((to_name, to_email)) if to_name else to_email
    msg["Subject"] = subject
    msg.set_content(body_text)
    msg.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    if port == _SSL_PORT:
        with smtplib.SMTP_SSL(host, port, timeout=_TIMEOUT_SECONDS, context=context) as server:
            if username:
                server.login(username, password or "")
            server.send_message(msg)
        return

    with smtplib.SMTP(host, port, timeout=_TIMEOUT_SECONDS) as server:
        server.ehlo()
        # Submission ports other than 465 are expected to upgrade via
        # STARTTLS; refusing to continue plaintext keeps credentials and
        # mail content off the wire unencrypted.
        server.starttls(context=context)
        server.ehlo()
        if username:
            server.login(username, password or "")
        server.send_message(msg)


async def send_smtp_email(
    *,
    host: str,
    port: int,
    username: str | None,
    password: str | None,
    from_address: str,
    from_name: str | None,
    to_email: str,
    to_name: str | None,
    subject: str,
    body_text: str,
    html_body: str,
) -> bool:
    """Send one email through a tenant SMTP account. Returns None when the
    server accepts the message, otherwise a stable error code the caller can
    surface: smtp_auth_failed when login or the sender is refused,
    invalid_recipient when the server rejects the recipient, or
    provider_rejected for anything else."""
    try:
        await asyncio.to_thread(
            _send_sync,
            host=host, port=port, username=username, password=password,
            from_address=from_address, from_name=from_name,
            to_email=to_email, to_name=to_name,
            subject=subject, body_text=body_text, html_body=html_body,
        )
        logger.info("SMTP send accepted by host=%s to=%s", host, to_email)
        return None
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPSenderRefused):
        logger.exception("SMTP authentication/sender refused host=%s to=%s", host, to_email)
        return "smtp_auth_failed"
    except smtplib.SMTPRecipientsRefused:
        logger.exception("SMTP recipients refused host=%s to=%s", host, to_email)
        return "invalid_recipient"
    except Exception:
        # Deliberately not logging credentials; host/to are enough to debug.
        logger.exception("SMTP send failed host=%s to=%s", host, to_email)
        return "provider_rejected"
