"""Transactional email."""
import html
import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_TEM_ENDPOINT = "https://api.scaleway.com/transactional-email/v1alpha1/regions/fr-par/emails"
_TIMEOUT = 10.0


def is_configured() -> bool:
    return bool(
        settings.scw_tem_secret_key and settings.scw_project_id and settings.email_from
    )


async def _send(
    *,
    to_email: str,
    to_name: str | None,
    subject: str,
    html_body: str,
    text_body: str,
    reply_to: str | None = None,
) -> bool:
    """Send one email via Scaleway Transactional Email. Returns True if the
    provider accepted it."""
    if not is_configured():
        logger.warning(
            "Email not configured (SCW_TEM_SECRET_KEY / SCW_PROJECT_ID / EMAIL_FROM); "
            "would have sent %r to %s",
            subject,
            to_email,
        )
        return False

    payload: dict = {
        "project_id": settings.scw_project_id,
        "from": {"name": settings.email_from_name, "email": settings.email_from},
        "to": [{"email": to_email, **({"name": to_name} if to_name else {})}],
        "subject": subject,
        "html": html_body,
        "text": text_body,
    }
    if reply_to:
        payload["additional_headers"] = [{"key": "Reply-To", "value": reply_to}]

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                _TEM_ENDPOINT,
                json=payload,
                headers={"X-Auth-Token": settings.scw_tem_secret_key},
            )
            resp.raise_for_status()
        logger.info("Sent %r to %s", subject, to_email)
        return True
    except Exception:
        logger.exception("Failed to send %r to %s", subject, to_email)
        return False


def _shell(body_html: str) -> str:
    """Minimal branded wrapper. Inline styles only — email clients ignore <style>."""
    return f"""\
<div style="background:#faf8f4;padding:32px 16px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
  <div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #e6e0d5;border-radius:14px;padding:32px;">
    <div style="font-family:Georgia,'Times New Roman',serif;font-size:22px;color:#18181b;letter-spacing:-0.01em;">Sovren</div>
    <div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10px;letter-spacing:0.18em;text-transform:uppercase;color:#8a6a2b;margin-top:6px;">
      Souveraineté&nbsp;·&nbsp;L3
    </div>
    <div style="height:1px;background:#e6e0d5;margin:22px 0;"></div>
    {body_html}
    <div style="height:1px;background:#e6e0d5;margin:26px 0 16px;"></div>
    <div style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10px;letter-spacing:0.14em;text-transform:uppercase;color:#6b6459;">
      France&nbsp;·&nbsp;Union européenne
    </div>
  </div>
</div>"""


def _row(label: str, value: str) -> str:
    return (
        f'<tr><td style="padding:6px 16px 6px 0;color:#6b6459;font-size:13px;vertical-align:top;">{html.escape(label)}</td>'
        f'<td style="padding:6px 0;color:#18181b;font-size:13px;">{html.escape(value)}</td></tr>'
    )


async def send_user_invite(*, to_email: str, invite_url: str, inviter_email: str) -> bool:
    """Invite a new teammate to an existing tenant. Sent in French (can be adjusted later),
    matching this app's primary market. Unlike the access-request flow there's no
    locale on the invitee yet to switch on."""
    subject = "Vous êtes invité·e à rejoindre Sovren"
    body = (
        f'<div style="font-size:17px;color:#18181b;margin-bottom:16px;">Vous êtes invité·e à rejoindre Sovren</div>'
        f'<div style="color:#18181b;font-size:14px;line-height:1.6;">'
        f"{html.escape(inviter_email)} vous invite à rejoindre son espace de travail Sovren. "
        f"Cliquez sur le lien ci-dessous pour créer votre mot de passe et activer votre compte."
        f"</div>"
        f'<div style="margin-top:20px;">'
        f'<a href="{html.escape(invite_url)}" style="display:inline-block;background:#18181b;color:#faf8f4;'
        f'padding:10px 20px;border-radius:8px;text-decoration:none;font-size:14px;">Activer mon compte</a>'
        f"</div>"
        f'<div style="margin-top:16px;color:#6b6459;font-size:12px;word-break:break-all;">{html.escape(invite_url)}</div>'
    )
    text = (
        f"{inviter_email} vous invite à rejoindre son espace de travail Sovren.\n\n"
        f"Activez votre compte : {invite_url}\n"
    )
    return await _send(
        to_email=to_email,
        to_name=None,
        subject=subject,
        html_body=_shell(body),
        text_body=text,
    )


async def send_access_request_notification(req) -> bool:
    """Tell the team a company asked for access. Reply-To is the requester, so
    answering the notification answers the prospect directly."""
    if not settings.access_request_notify_to:
        logger.warning("ACCESS_REQUEST_NOTIFY_TO unset; no internal notification sent")
        return False

    rows = "".join(
        [
            _row("Company", req.company),
            _row("Name", req.full_name),
            _row("Email", req.email),
            _row("Role", req.job_title or "—"),
            _row("Language", req.locale),
        ]
    )
    message_block = (
        f'<div style="margin-top:18px;color:#6b6459;font-size:13px;">Message</div>'
        f'<div style="margin-top:6px;color:#18181b;font-size:14px;line-height:1.6;white-space:pre-wrap;">'
        f"{html.escape(req.message)}</div>"
        if req.message
        else ""
    )
    body = (
        f'<div style="font-size:17px;color:#18181b;margin-bottom:16px;">New access request</div>'
        f'<table style="border-collapse:collapse;">{rows}</table>{message_block}'
    )

    text = (
        f"New access request\n\n"
        f"Company: {req.company}\nName: {req.full_name}\nEmail: {req.email}\n"
        f"Role: {req.job_title or '-'}\nLanguage: {req.locale}\n"
        f"\nMessage:\n{req.message or '-'}\n"
    )

    return await _send(
        to_email=settings.access_request_notify_to,
        to_name=None,
        subject=f"Access request — {req.company}",
        html_body=_shell(body),
        text_body=text,
        reply_to=req.email,
    )


async def send_plain_email(
    *,
    to_email: str,
    subject: str,
    body_text: str,
    to_name: str | None = None,
    reply_to: str | None = None,
) -> bool:
    """Send a free-form plain-text email through the branded shell, e.g. from
    a workflow send_email step. The body is escaped before being embedded."""
    body_html = (
        f'<div style="font-size:14px;line-height:1.6;color:#3f3f46;white-space:pre-wrap;">'
        f"{html.escape(body_text)}</div>"
    )
    return await _send(
        to_email=to_email,
        to_name=to_name,
        subject=subject,
        html_body=_shell(body_html),
        text_body=body_text,
        reply_to=reply_to,
    )


async def send_credit_alert_email(*, to_email: str, to_name: str | None, title: str, body: str) -> bool:
    """Notify one tenant admin about a Sovren-credit threshold/cutoff event."""
    html_body = (
        f'<div style="font-size:17px;color:#18181b;margin-bottom:16px;">{html.escape(title)}</div>'
        f'<div style="color:#18181b;font-size:14px;line-height:1.6;">{html.escape(body)}</div>'
    )
    return await _send(
        to_email=to_email, to_name=to_name, subject=title,
        html_body=_shell(html_body), text_body=body,
    )


async def send_access_request_acknowledgement(req) -> bool:
    """Confirm receipt to the person who asked, in the language they used, and
    echo back what they sent so they have a record of it."""
    fr = req.locale == "fr"

    subject = (
        "Nous avons bien reçu votre demande — Sovren"
        if fr
        else "We've received your request — Sovren"
    )
    intro = (
        f"Bonjour {html.escape(req.full_name)},"
        if fr
        else f"Hello {html.escape(req.full_name)},"
    )
    lead = (
        "Merci pour votre demande d'accès à Sovren. Nous revenons vers vous sous deux jours "
        "ouvrés. Si votre dossier avance, nous ouvrons un espace d'essai à votre nom afin que "
        "vous puissiez tester avant notre échange."
        if fr
        else "Thank you for requesting access to Sovren. We come back to you within two working "
        "days. If it moves forward, we open a trial workspace in your name so you can test "
        "before we speak."
    )
    recap_title = "Ce que vous nous avez transmis" if fr else "What you sent us"
    rows = "".join(
        [
            _row("Entreprise" if fr else "Company", req.company),
            _row("Nom" if fr else "Name", req.full_name),
            _row("E-mail", req.email),
            _row("Fonction" if fr else "Role", req.job_title or "—"),
        ]
    )
    message_block = (
        f'<div style="margin-top:14px;color:#6b6459;font-size:13px;">Message</div>'
        f'<div style="margin-top:6px;color:#18181b;font-size:14px;line-height:1.6;white-space:pre-wrap;">'
        f"{html.escape(req.message)}</div>"
        if req.message
        else ""
    )
    sign = (
        "Rien à faire de votre côté pour l'instant."
        if fr
        else "Nothing to do on your side for now."
    )

    body = (
        f'<div style="font-size:15px;color:#18181b;">{intro}</div>'
        f'<div style="margin-top:12px;font-size:15px;line-height:1.65;color:#3f3f46;">{lead}</div>'
        f'<div style="margin-top:24px;font-family:ui-monospace,monospace;font-size:10px;letter-spacing:0.16em;'
        f'text-transform:uppercase;color:#8a6a2b;">{recap_title}</div>'
        f'<table style="border-collapse:collapse;margin-top:10px;">{rows}</table>{message_block}'
        f'<div style="margin-top:22px;font-size:14px;color:#6b6459;">{sign}</div>'
    )

    text_lines = [
        intro,
        "",
        lead,
        "",
        f"{recap_title}:",
        f"{'Entreprise' if fr else 'Company'}: {req.company}",
        f"{'Nom' if fr else 'Name'}: {req.full_name}",
        f"E-mail: {req.email}",
        f"{'Fonction' if fr else 'Role'}: {req.job_title or '-'}",
    ]
    if req.message:
        text_lines += ["", "Message:", req.message]
    text_lines += ["", sign, "", "Sovren — France · Union européenne"]

    return await _send(
        to_email=req.email,
        to_name=req.full_name,
        subject=subject,
        html_body=_shell(body),
        text_body="\n".join(text_lines),
        reply_to=settings.access_request_notify_to or None,
    )
