"""Durable, preference-aware email delivery for in-app notifications."""
import uuid
import logging
from datetime import UTC, datetime, timedelta

import nh3
from sqlalchemy import or_, select

from app.clients.email import send_credit_alert_email, send_plain_email
from app.db.celery_session import tenant_scoped_session
from app.models import Notification, NotificationEmailDelivery, NotificationPreference, User

MAX_ATTEMPTS = 5
RETRY_DELAYS_SECONDS = (60, 300, 900, 3600, 21600)
logger = logging.getLogger(__name__)


async def process_due_emails(tenant_id: uuid.UUID, limit: int = 50) -> int:
    """Send due rows under row locks so concurrent workers cannot double-send.

    Email is at least once: a process dying after provider acceptance but before
    DB commit can cause a retry. Provider-independent exactly-once is not
    possible here; the notification ID is retained as our delivery key.
    """
    now = datetime.now(UTC)
    processed = 0
    async with tenant_scoped_session() as db:
        due = (await db.scalars(
            select(NotificationEmailDelivery)
            .where(
                NotificationEmailDelivery.tenant_id == tenant_id,
                NotificationEmailDelivery.status.in_(["pending", "retry"]),
                or_(NotificationEmailDelivery.next_attempt_at.is_(None), NotificationEmailDelivery.next_attempt_at <= now),
            )
            .order_by(NotificationEmailDelivery.created_at, NotificationEmailDelivery.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )).all()
        for delivery in due:
            notification = await db.get(Notification, delivery.notification_id) if delivery.notification_id else None
            user = await db.get(User, delivery.user_id)
            pref = await db.scalar(select(NotificationPreference).where(
                NotificationPreference.tenant_id == tenant_id,
                NotificationPreference.user_id == delivery.user_id,
            ))
            kind = notification.type if notification is not None else delivery.kind
            if user is None or not user.is_active or (notification is None and kind != "announcement"):
                delivery.status = "cancelled"
            elif notification is not None and notification.expires_at is not None and notification.expires_at <= now:
                delivery.status = "cancelled"
            elif kind in {"credit_threshold", "credit_exhausted"} and notification is not None:
                if (pref is not None and not pref.email_credit_alerts) or notification.resolved_at is not None:
                    delivery.status = "cancelled"
                else:
                    try:
                        success = await send_credit_alert_email(
                            to_email=user.email, to_name=None,
                            title=notification.title, body=notification.body,
                        )
                    except Exception:
                        logger.warning("Credit alert email delivery failed for notification %s", notification.id)
                        success = False
                    _record_result(delivery, success, now)
            elif kind == "announcement":
                if pref is None or not pref.email_announcements:
                    delivery.status = "cancelled"
                else:
                    subject = notification.title if notification is not None else delivery.subject
                    body = notification.body if notification is not None else delivery.body_text
                    if not subject or not body:
                        delivery.status = "cancelled"
                        processed += 1
                        continue
                    try:
                        success = await send_plain_email(
                            to_email=user.email, subject=subject,
                            body_text=nh3.clean(body, tags=set()),
                        )
                    except Exception:
                        logger.warning("Announcement email delivery failed for delivery %s", delivery.id)
                        success = False
                    _record_result(delivery, success, now)
            else:
                delivery.status = "cancelled"
            processed += 1
        if processed:
            await db.commit()
    return processed


def _record_result(delivery: NotificationEmailDelivery, success: bool, now: datetime) -> None:
    delivery.attempts += 1
    if success:
        delivery.status = "sent"
        delivery.sent_at = now
        delivery.next_attempt_at = None
    elif delivery.attempts >= MAX_ATTEMPTS:
        delivery.status = "failed"
        delivery.next_attempt_at = None
    else:
        delivery.status = "retry"
        delivery.next_attempt_at = now + timedelta(seconds=RETRY_DELAYS_SECONDS[delivery.attempts - 1])
