import logging
import uuid

from app.domains.notifications.services.dispatch import notify_tenant_admins
from app.integrations.email import send_credit_alert_email

logger = logging.getLogger(__name__)


async def send_credit_alert(tenant_id: uuid.UUID, *, type: str, title: str, body: str) -> None:
    """Create an in-app admin-lane Notification and send an email for
    every admin of this tenant. Best-effort per recipient -- one admin's
    email failing (or the email service being unconfigured) never blocks
    the others or the in-app notification, which is always created
    regardless."""
    admins = await notify_tenant_admins(tenant_id, type=type, title=title, body=body)

    for admin in admins:
        try:
            await send_credit_alert_email(to_email=admin.email, to_name=None, title=title, body=body)
        except Exception:
            logger.exception("Failed to send credit alert email to %s", admin.email)
