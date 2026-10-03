"""Email-sending tools for workflows (and agents explicitly granted them).

Two transports share the same argument contract and JSON result shape:

- `send_email` (registered handler): sends through the platform mailer
  (app.integrations.email, Scaleway TEM).
- `make_email_connector_tool(...)`: binds the same call to a tenant's own
  SMTP connector, so a workflow sends under the tenant's sender identity.
  The connector slug comes from the tool definition server-side, so a
  caller can never pick which account sends.

Both always return a JSON string ({"sent": true} or {"sent": false,
"error": ...}) so a workflow conditional edge can branch on the outcome;
they never raise for recipient/config/provider problems.
"""

import html
import json
import logging
from typing import Annotated

from langchain_core.tools import StructuredTool, tool
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.execution_context import current_context
from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.domains.connectors.service import get_connector_credentials
from app.integrations.email import is_configured, send_plain_email
from app.integrations.smtp import send_smtp_email
from app.models import Connector

logger = logging.getLogger(__name__)

_EMAIL = TypeAdapter(EmailStr)
_MAX_SUBJECT_CHARS = 200
_MAX_BODY_CHARS = 50_000
_MAX_NAME_CHARS = 200
_DEFAULT_SMTP_PORT = 587


def _normalize_args(
    to: str,
    subject: str,
    body: str,
    to_name: str | None,
) -> tuple[str, str, str, str | None, str | None]:
    """Validate and normalize the shared send_email arguments. Returns
    (to, subject, body, to_name, error_json); error_json is the ready-made
    JSON failure result when non-None."""
    to = (to or "").strip()
    try:
        _EMAIL.validate_python(to)
    except ValidationError:
        return to, subject, body, to_name, json.dumps({"sent": False, "error": "invalid_recipient"})

    subject = (subject or "").strip()
    body = body or ""
    if not subject or not body.strip():
        return to, subject, body, to_name, json.dumps({"sent": False, "error": "empty_subject_or_body"})
    if len(subject) > _MAX_SUBJECT_CHARS or len(body) > _MAX_BODY_CHARS:
        return to, subject, body, to_name, json.dumps({"sent": False, "error": "content_too_large"})
    if to_name is not None and len(to_name) > _MAX_NAME_CHARS:
        to_name = to_name[:_MAX_NAME_CHARS]
    return to, subject, body, to_name, None


def _log_send(sent: bool, to: str, transport: str) -> None:
    if not sent:
        return
    ctx = current_context()
    logger.info(
        "send_email delivered transport=%s to=%s tenant=%s agent=%s run=%s",
        transport,
        to,
        ctx.tenant_id if ctx else None,
        ctx.agent_slug if ctx else None,
        ctx.run_id if ctx else None,
    )


@tool
async def send_email(
    to: Annotated[str, "Recipient email address (a single address)"],
    subject: Annotated[str, "Email subject line"],
    body: Annotated[str, "Plain-text email body"],
    to_name: Annotated[str | None, "Recipient display name"] = None,
) -> str:
    """Send one email through the platform transactional mailer.

    Intended for workflow tool nodes, typically behind an ask_user
    confirmation step. Returns a JSON object: {"sent": true} when the
    provider accepts the message, or {"sent": false, "error": "<reason>"}
    on invalid input, missing mailer configuration, or provider failure.
    """
    to, subject, body, to_name, error = _normalize_args(to, subject, body, to_name)
    if error is not None:
        return error

    if not is_configured():
        return json.dumps({"sent": False, "error": "email_not_configured"})

    sent = await send_plain_email(to_email=to, to_name=to_name, subject=subject, body_text=body)
    _log_send(sent, to, "platform")
    return json.dumps({"sent": sent, **({} if sent else {"error": "provider_rejected"})})


async def _get_smtp_connector(connector_slug: str) -> Connector | None:
    """Return the tenant's SMTP connector by slug, or None when the tenant
    has no such connector or no tenant is in context. Scoped like
    get_first_jira_connector so a workflow can never send through another
    tenant's mail account."""
    tenant_id = get_current_tenant()
    if tenant_id is None:
        return None
    async with tenant_scoped_session() as session:
        return await session.scalar(
            select(Connector).where(
                Connector.connector_type == "smtp",
                Connector.slug == connector_slug,
                Connector.tenant_id == tenant_id,
            )
        )


async def send_via_smtp_connector(
    connector_slug: str,
    to: str,
    subject: str,
    body: str,
    to_name: str | None = None,
) -> str:
    """Send one email through a tenant SMTP connector (same result contract
    as the send_email tool)."""
    to, subject, body, to_name, error = _normalize_args(to, subject, body, to_name)
    if error is not None:
        return error

    connector = await _get_smtp_connector(connector_slug)
    if connector is None:
        return json.dumps({"sent": False, "error": "connector_not_found"})

    creds = get_connector_credentials(connector)
    host = str(creds.get("host") or "").strip()
    from_address = str(creds.get("from_address") or "").strip()
    if not host or not from_address:
        return json.dumps({"sent": False, "error": "connector_credentials_invalid"})
    try:
        port = int(creds.get("port") or _DEFAULT_SMTP_PORT)
    except (TypeError, ValueError):
        return json.dumps({"sent": False, "error": "connector_credentials_invalid"})

    body_html = (
        f'<div style="font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;'
        f'font-size:14px;line-height:1.6;color:#3f3f46;white-space:pre-wrap;">'
        f"{html.escape(body)}</div>"
    )
    error = await send_smtp_email(
        host=host,
        port=port,
        username=creds.get("username") or None,
        password=creds.get("password") or None,
        from_address=from_address,
        from_name=creds.get("from_name") or None,
        to_email=to,
        to_name=to_name,
        subject=subject,
        body_text=body,
        html_body=body_html,
    )
    sent = error is None
    _log_send(sent, to, "smtp")
    return json.dumps({"sent": sent, **({} if sent else {"error": error})})


def make_email_connector_tool(slug: str, connector_slug: str, description: str) -> StructuredTool:
    """Build a workflow tool step that sends through a tenant SMTP connector.
    The connector slug is captured server-side here, mirroring how
    make_snowflake_definition_tools binds its connector."""
    async def _run(to: str, subject: str, body: str, to_name: str | None = None) -> str:
        return await send_via_smtp_connector(connector_slug, to, subject, body, to_name)

    return StructuredTool.from_function(
        coroutine=_run,
        name=slug.replace("-", "_"),
        description=description,
    )
