import logging
import uuid

from sqlalchemy import select

from app.db.session import async_session_factory
from app.integrations.email import send_credit_alert_email
from app.models import Notification, User, UserRole

logger = logging.getLogger(__name__)


async def notify_tenant_admins(tenant_id: uuid.UUID, *, type: str, title: str, body: str) -> None:
    """Create an in-app Notification and send an email for every admin of
    this tenant. Best-effort per recipient -- one admin's email failing
    (or the email service being unconfigured) never blocks the others or
    the in-app notification, which is always created regardless."""
    async with async_session_factory() as session:
        admins = (await session.scalars(
            select(User).where(
                User.tenant_id == tenant_id,
                User.role.in_([UserRole.ADMIN, UserRole.AI_ADMIN]),
            )
        )).all()

        for admin in admins:
            session.add(Notification(
                tenant_id=tenant_id, user_id=admin.id, type=type, title=title, body=body,
            ))
        await session.commit()

    for admin in admins:
        try:
            await send_credit_alert_email(to_email=admin.email, to_name=None, title=title, body=body)
        except Exception:
            logger.exception("Failed to send credit alert email to %s", admin.email)
