"""Celery tasks: purge expired chat attachments, and permanently erase a tenant."""

import logging
import uuid

from app.celery_app import celery_app
from app.db.celery_session import run_async
from app.core.tenant_task import TenantTask
from app.domains.connectors.s3_client import build_s3_client

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3)
def purge_expired_attachments(self):
    """Dispatcher: fan out one purge task per active tenant."""
    async def _dispatch():
        from app.db.celery_session import iter_active_tenant_ids
        for tid in await iter_active_tenant_ids():
            purge_expired_attachments_for_tenant.delay(tenant_id=str(tid))

    run_async(_dispatch())


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def purge_expired_attachments_for_tenant(self, tenant_id: str):
    """Delete S3 objects and DB rows for one tenant's attachments past retention."""
    run_async(_purge())


async def _purge():
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.db.celery_session import tenant_scoped_session
    from app.models import ChatAttachment

    async with tenant_scoped_session() as db:
        s3_client = await build_s3_client(db)

        now = datetime.now(timezone.utc)
        result = await db.execute(
            select(ChatAttachment).where(ChatAttachment.retention_until <= now)
        )
        expired = result.scalars().all()

        deleted_count = 0
        for att in expired:
            if s3_client:
                try:
                    s3_client.delete_object(Bucket=att.s3_bucket, Key=att.s3_key)
                    logger.info("Deleted S3 object s3://%s/%s", att.s3_bucket, att.s3_key)
                except Exception:
                    logger.exception("Failed to delete S3 object %s", att.s3_key)
            await db.delete(att)
            deleted_count += 1

        await db.commit()
        logger.info("Purged %d expired chat attachments", deleted_count)
