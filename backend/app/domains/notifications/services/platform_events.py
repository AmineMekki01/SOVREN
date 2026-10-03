"""Turn durable platform records into staff-only, metadata-only inbox events.

Polling the source tables with idempotency keys avoids losing an alert when a
request succeeds but the notification worker is temporarily unavailable.
"""
import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select

from app.db.celery_session import get_celery_session_factory
from app.models import AccessRequest, IssueReport, Notification, NotificationBatch, User


async def reconcile_platform_events() -> int:
    factory = get_celery_session_factory()
    created = 0
    async with factory() as db:
        staff = (await db.scalars(select(User).where(
            User.is_platform_staff.is_(True), User.is_active.is_(True),
        ))).all()
        if not staff:
            return 0
        staff_by_tenant = defaultdict(list)
        for user in staff:
            staff_by_tenant[user.tenant_id].append(user)
        event_groups = (
            ("access_request", "New access request", "An access request needs review.", "platform_access_requests",
             (await db.scalars(select(AccessRequest.id).where(AccessRequest.status == "new"))).all()),
            ("issue_report", "New issue report", "An issue report needs review.", "platform_issue_reports",
             (await db.scalars(select(IssueReport.id).where(IssueReport.status.in_(["open", "investigating"])))).all()),
        )
        active_keys = {
            f"platform:{kind}:{event_id}"
            for kind, _, _, _, ids in event_groups for event_id in ids
        }
        existing_keys = set((await db.execute(select(
            NotificationBatch.tenant_id, NotificationBatch.idempotency_key,
        ).where(
            NotificationBatch.tenant_id.in_(staff_by_tenant),
            NotificationBatch.idempotency_key.in_(active_keys),
        ))).all()) if active_keys else set()
        for kind, title, body, action, ids in event_groups:
            for event_id in ids:
                key = f"platform:{kind}:{event_id}"
                for tenant_id, recipients in staff_by_tenant.items():
                    if (tenant_id, key) in existing_keys:
                        continue
                    batch = NotificationBatch(
                        id=uuid.uuid4(), tenant_id=tenant_id,
                        audience="platform", type=kind, idempotency_key=key, recipient_count=len(recipients),
                    )
                    db.add(batch)
                    existing_keys.add((tenant_id, key))
                    for recipient in recipients:
                        db.add(Notification(
                            tenant_id=tenant_id, user_id=recipient.id,
                            batch_id=batch.id, category="platform", type=kind,
                            priority="important", action=action, title=title, body=body,
                        ))
                        created += 1
        resolved = 0
        historical = (await db.execute(select(Notification, NotificationBatch.idempotency_key).join(
            NotificationBatch, Notification.batch_id == NotificationBatch.id,
        ).where(
            Notification.category == "platform",
            Notification.resolved_at.is_(None),
            NotificationBatch.type.in_(["access_request", "issue_report"]),
        ))).all()
        for notification, key in historical:
            if key not in active_keys:
                notification.resolved_at = datetime.now(UTC)
                resolved += 1
        if created or resolved:
            await db.commit()
    return created
