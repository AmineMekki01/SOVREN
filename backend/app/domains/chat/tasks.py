"""Celery tasks: retention of Sovren-owned attachment metadata only."""

import logging
import time
import uuid

from app.celery_app import celery_app
from app.db.celery_session import run_async
from app.core.tenant_task import TenantTask

logger = logging.getLogger(__name__)
_PURGE_BATCH_SIZE = 100
_EXTRACT_RETRY_COUNTDOWN = 60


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


@celery_app.task(
    bind=True,
    base=TenantTask,
    max_retries=2,
    soft_time_limit=300,
    acks_late=True,
)
def extract_attachment_text(self, attachment_id: str, tenant_id: str):
    """Download a chat attachment from the tenant's S3 bucket and extract its
    text, marking the row ready or failed.

    Idempotent: a redelivery skips rows already extracted. The status column
    is the durable handoff -- a worker crash leaves the row at "extracting",
    and re-dispatching the task completes it.
    """
    started = time.monotonic()
    try:
        result = run_async(_extract_attachment(uuid.UUID(attachment_id)))
        logger.info(
            "attachment_extraction attachment=%s duration_ms=%d result=%s",
            attachment_id, int((time.monotonic() - started) * 1000), result,
        )
        return result
    except Exception as exc:
        logger.exception(
            "attachment_extraction attachment=%s failed on attempt %d",
            attachment_id, self.request.retries + 1,
        )
        run_async(_mark_extraction_failed(uuid.UUID(attachment_id)))
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=_EXTRACT_RETRY_COUNTDOWN)
        return "failed"


async def _extract_attachment(attachment_id: uuid.UUID) -> str:
    from app.core.tenant_context import get_current_tenant
    from app.db.celery_session import tenant_scoped_session
    from app.models import ChatAttachment

    async with tenant_scoped_session() as db:
        att = await db.get(ChatAttachment, attachment_id)
        tenant_id = get_current_tenant()
        if att is None or (tenant_id is not None and att.tenant_id != tenant_id):
            return "missing"
        if att.extraction_status == "ready":
            return "ready"
        await _run_extraction(db, att)
        return "ready"


async def _mark_extraction_failed(attachment_id: uuid.UUID) -> None:
    from app.core.tenant_context import get_current_tenant
    from app.db.celery_session import tenant_scoped_session
    from app.models import ChatAttachment

    async with tenant_scoped_session() as db:
        att = await db.get(ChatAttachment, attachment_id)
        tenant_id = get_current_tenant()
        if (
            att is not None
            and (tenant_id is None or att.tenant_id == tenant_id)
            and att.extraction_status != "ready"
        ):
            att.extraction_status = "failed"
            await db.commit()


async def _run_extraction(db, att) -> None:
    from app.domains.chat.services.parsers import parse_upload
    from app.domains.connectors.services.s3_client import build_s3_client

    client = await build_s3_client(db)
    if client is None:
        raise RuntimeError("No S3 connector available for attachment extraction")

    obj = client.get_object(Bucket=att.s3_bucket, Key=att.s3_key)
    content = obj["Body"].read()
    att.extracted_text = await parse_upload(content, att.mime_type, att.filename)
    att.extraction_status = "ready"
    await db.commit()
