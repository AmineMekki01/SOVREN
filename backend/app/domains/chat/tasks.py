"""Celery tasks: retention of Sovren-owned attachment metadata only."""

import logging

from app.celery_app import celery_app
from app.db.celery_session import run_async
from app.core.tenant_task import TenantTask

logger = logging.getLogger(__name__)
_PURGE_BATCH_SIZE = 100


@celery_app.task(bind=True, max_retries=3)
def purge_expired_attachments(self):
    """Dispatcher: fan out one purge task per active tenant."""
    async def _dispatch():
        from app.db.celery_session import iter_active_tenant_ids
        for tid in await iter_active_tenant_ids():
            purge_expired_attachments_for_tenant.apply_async(
                kwargs={"tenant_id": str(tid)},
                task_id=f"attachment-retention:{tid}",
            )

    run_async(_dispatch())


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def purge_expired_attachments_for_tenant(self, tenant_id: str):
    """Remove expired Sovren attachment pointers for one tenant.

    Attachments live in the tenant's own S3 connector. Sovren never deletes
    those objects; retention only removes our metadata/reference.
    """
    try:
        return run_async(_purge())
    except Exception as exc:
        logger.exception("Attachment retention failed for tenant %s", tenant_id)
        raise self.retry(exc=exc, countdown=min(3600, 60 * (2 ** self.request.retries)))


async def _purge():
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.db.celery_session import tenant_scoped_session
    from app.models import ChatAttachment

    async with tenant_scoped_session() as db:
        now = datetime.now(timezone.utc)
        result = await db.execute(
            select(ChatAttachment)
            .where(ChatAttachment.retention_until <= now)
            .order_by(ChatAttachment.retention_until, ChatAttachment.id)
            .limit(_PURGE_BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )
        expired = result.scalars().all()

        deleted_count = 0
        for att in expired:
            await db.delete(att)
            deleted_count += 1

        await db.commit()
        logger.info("Purged %d expired chat attachments", deleted_count)
        return deleted_count
