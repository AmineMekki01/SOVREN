"""Tenant-scoped in-app delivery with an audited event and email outbox.

The batch and every recipient row commit together. A caller may provide an
idempotency key when a request can be retried (notably announcements).
"""
import uuid
import hashlib
import json
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException

from app.db.session import tenant_scoped_session
from app.domains.usage.services.audit import record_audit
from app.models import (
    Notification,
    NotificationBatch,
    NotificationEmailDelivery,
    NotificationPreference,
    User,
    UserRole,
)


def _action_for(type: str, agent_slug: str | None) -> str:
    if type in {"credit_threshold", "credit_exhausted"}:
        return "usage"
    if type == "sovereignty_drift":
        return "agents"
    if type == "conversation_shared":
        return "conversation"
    if type == "announcement" and agent_slug:
        return "agent"
    return "none"


def _priority_for(type: str) -> str:
    return "important" if type in {"credit_threshold", "credit_exhausted", "sovereignty_drift"} else "normal"


async def _deliver(
    tenant_id: uuid.UUID,
    *,
    audience: str,
    type: str,
    title: str,
    body: str,
    agent_slug: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None,
    idempotency_key: str | None = None,
) -> Sequence[User]:
    # Keep caller-controlled keys out of the platform event namespace.
    batch_key = (
        f"tenant:{audience}:{hashlib.sha256(idempotency_key.encode()).hexdigest()}"
        if idempotency_key else None
    )
    payload_hash = hashlib.sha256(json.dumps(
        [audience, type, title, body, agent_slug], ensure_ascii=False,
    ).encode()).hexdigest()
    async with tenant_scoped_session() as session:
        if batch_key:
            existing = await session.scalar(select(NotificationBatch).where(
                NotificationBatch.tenant_id == tenant_id,
                NotificationBatch.idempotency_key == batch_key,
            ))
            if existing is not None:
                if existing.payload_hash != payload_hash:
                    raise HTTPException(status_code=409, detail="Idempotency key was used for another notification")
                return (await session.scalars(
                    select(User).join(Notification, Notification.user_id == User.id)
                    .where(Notification.batch_id == existing.id)
                )).all()

        stmt = select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))
        if audience == "admin":
            stmt = stmt.where(User.role.in_([UserRole.ADMIN, UserRole.AI_ADMIN]))
        elif audience != "user":
            raise ValueError(f"Unsupported notification audience: {audience}")
        candidates = (await session.scalars(stmt)).all()
        preferences = {
            pref.user_id: pref
            for pref in (await session.scalars(
                select(NotificationPreference).where(NotificationPreference.tenant_id == tenant_id)
            )).all()
        }
        recipients = [
            user for user in candidates
            if type != "announcement"
            or preferences.get(user.id) is None
            or preferences[user.id].in_app_announcements
        ]

        batch = NotificationBatch(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            audience=audience,
            type=type,
            idempotency_key=batch_key,
            payload_hash=payload_hash,
            recipient_count=len(recipients),
        )
        session.add(batch)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            if not batch_key:
                raise
            existing = await session.scalar(select(NotificationBatch).where(
                NotificationBatch.tenant_id == tenant_id,
                NotificationBatch.idempotency_key == batch_key,
            ))
            if existing is None:
                raise
            if existing.payload_hash != payload_hash:
                raise HTTPException(status_code=409, detail="Idempotency key was used for another notification")
            return (await session.scalars(
                select(User).join(Notification, Notification.user_id == User.id)
                .where(Notification.batch_id == existing.id)
            )).all()

        recipient_ids = {user.id for user in recipients}
        for recipient in candidates:
            notification = Notification(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                user_id=recipient.id,
                batch_id=batch.id,
                category=audience,
                type=type,
                title=title,
                body=body,
                priority=_priority_for(type),
                action=_action_for(type, agent_slug),
                agent_slug=agent_slug,
            )
            if recipient.id in recipient_ids:
                session.add(notification)
            pref = preferences.get(recipient.id)
            wants_email = (
                (type in {"credit_threshold", "credit_exhausted"} and (pref is None or pref.email_credit_alerts))
                or (type == "announcement" and pref is not None and pref.email_announcements)
            )
            if wants_email:
                session.add(NotificationEmailDelivery(
                    tenant_id=tenant_id,
                    user_id=recipient.id,
                    notification_id=notification.id if recipient.id in recipient_ids else None,
                    kind=type if recipient.id not in recipient_ids else None,
                    subject=title if recipient.id not in recipient_ids else None,
                    body_text=body if recipient.id not in recipient_ids else None,
                ))

        if actor_user_id is not None and actor_email is not None:
            await record_audit(
                session,
                actor_email=actor_email,
                actor_user_id=actor_user_id,
                action="notification.broadcast",
                target_type="notification_batch",
                target_id=str(batch.id),
                audience=audience,
                recipients=len(recipients),
                notification_type=type,
            )
        await session.commit()
        return recipients


async def notify_tenant_admins(
    tenant_id: uuid.UUID, *, type: str, title: str, body: str,
    agent_slug: str | None = None, idempotency_key: str | None = None,
) -> Sequence[User]:
    """Send a tenant operations notice to active tenant admins."""
    return await _deliver(
        tenant_id, audience="admin", type=type, title=title, body=body,
        agent_slug=agent_slug, idempotency_key=idempotency_key,
    )


async def notify_tenant_users(
    tenant_id: uuid.UUID, *, type: str, title: str, body: str,
    agent_slug: str | None = None, actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None, idempotency_key: str | None = None,
) -> Sequence[User]:
    """Send a product notice to active users, respecting announcement opt-out."""
    return await _deliver(
        tenant_id, audience="user", type=type, title=title, body=body,
        agent_slug=agent_slug, actor_user_id=actor_user_id,
        actor_email=actor_email, idempotency_key=idempotency_key,
    )
