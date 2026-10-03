"""Periodic, tenant-scoped notification maintenance."""
import logging

from app.celery_app import celery_app
from app.core.tenant_task import TenantTask
from app.db.celery_session import iter_active_tenant_ids, run_async
from app.domains.notifications.services.email_outbox import process_due_emails
from app.domains.notifications.services.lifecycle import resolve_stale_credit_alerts
from app.domains.notifications.services.platform_events import reconcile_platform_events

logger = logging.getLogger(__name__)


@celery_app.task
def process_notification_queues() -> None:
    platform_error = None
    try:
        run_async(reconcile_platform_events())
    except Exception as exc:
        platform_error = exc
        logger.exception("Platform notification reconciliation failed")
    for tenant_id in run_async(iter_active_tenant_ids()):
        process_tenant_notifications.delay(tenant_id=str(tenant_id))
    if platform_error is not None:
        raise RuntimeError("Platform notification reconciliation failed") from platform_error


@celery_app.task(base=TenantTask)
def process_tenant_notifications(tenant_id: str) -> dict:
    import uuid

    tid = uuid.UUID(tenant_id)
    errors = []
    resolved = 0
    emailed = 0
    try:
        resolved = run_async(resolve_stale_credit_alerts(tid))
    except Exception as exc:
        logger.exception("Credit notification reconciliation failed for tenant %s", tid)
        errors.append(exc)
    try:
        emailed = run_async(process_due_emails(tid))
    except Exception as exc:
        logger.exception("Notification email delivery failed for tenant %s", tid)
        errors.append(exc)
    if errors:
        raise RuntimeError("Tenant notification maintenance failed") from errors[0]
    return {"resolved": resolved, "emails_processed": emailed}
