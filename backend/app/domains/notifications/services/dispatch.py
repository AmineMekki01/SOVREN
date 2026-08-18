"""Generic in-app notification dispatch, usable from anywhere in the
backend. Two lanes only: "admin" (tenant ops -- credit alerts, etc.) and
"user" (product-facing -- broadcasts, task results). Both return the
resolved recipient list, not just a count, so a caller that also needs
to act per-recipient (see credit_alerts.send_credit_alert, which emails
each admin) doesn't have to run the same query twice."""
import uuid
from collections.abc import Sequence

from sqlalchemy import select

from app.db.session import tenant_scoped_session
from app.models import Notification, User, UserRole


def _add_notifications(
    session, tenant_id: uuid.UUID, recipients: Sequence[User], *,
    category: str, type: str, title: str, body: str, agent_slug: str | None = None,
) -> None:
    for recipient in recipients:
        session.add(Notification(
            tenant_id=tenant_id, user_id=recipient.id, category=category,
            type=type, title=title, body=body, agent_slug=agent_slug,
        ))


async def notify_tenant_admins(
    tenant_id: uuid.UUID, *, type: str, title: str, body: str, agent_slug: str | None = None,
) -> Sequence[User]:
    """Admin lane: every ADMIN/AI_ADMIN in the tenant."""
    async with tenant_scoped_session() as session:
        admins = (await session.scalars(
            select(User).where(User.tenant_id == tenant_id, User.role.in_([UserRole.ADMIN, UserRole.AI_ADMIN]))
        )).all()
        _add_notifications(session, tenant_id, admins, category="admin", type=type, title=title, body=body, agent_slug=agent_slug)
        await session.commit()
    return admins


async def notify_tenant_users(
    tenant_id: uuid.UUID, *, type: str, title: str, body: str, agent_slug: str | None = None,
) -> Sequence[User]:
    """User lane: every active user in the tenant (admins included, since
    they're users too)."""
    async with tenant_scoped_session() as session:
        users = (await session.scalars(
            select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))
        )).all()
        _add_notifications(session, tenant_id, users, category="user", type=type, title=title, body=body, agent_slug=agent_slug)
        await session.commit()
    return users
