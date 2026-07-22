"""Celery tasks: purge expired chat attachments, and permanently erase a tenant."""

import logging
import uuid

from app.celery_app import celery_app
from app.db.celery_session import run_async
from app.tasks.base import TenantTask

logger = logging.getLogger(__name__)


async def _build_s3_client(db):
    """The tenant's configured S3 client, or None if uploads were never set up.

    Shared by the expired-attachment purge and the full tenant purge -- both
    need to delete objects from wherever this tenant's uploads actually live.

    Mirrors the exact connector-resolution order `chat_upload.py` and
    `feedback.py` use to *write* these objects in the first place: an
    explicit `s3_connector_id` if set, else whatever "s3"-type connector the
    tenant has. Checking only `s3_connector_id` (as this used to) would
    silently skip real objects for any tenant relying on that fallback --
    the exact same tenant's uploads went through the same fallback to land
    in S3, so deleting them has to resolve the connector the same way.
    """
    from sqlalchemy import select

    from app.models import Connector, UploadSettings

    upload_settings = await db.scalar(select(UploadSettings))
    if not upload_settings:
        return None

    connector = None
    if upload_settings.s3_connector_id:
        connector = await db.scalar(
            select(Connector).where(Connector.id == upload_settings.s3_connector_id)
        )
    if connector is None:
        connector = await db.scalar(
            select(Connector).where(Connector.connector_type == "s3")
        )
    if not connector:
        return None

    from app.services.secret_schemas import DEFAULT_S3_REGION
    from app.services.secrets import get_connector_credentials

    credentials = get_connector_credentials(connector)

    import boto3

    kwargs = {
        "aws_access_key_id": credentials.get("access_key"),
        "aws_secret_access_key": credentials.get("secret_key"),
        "region_name": credentials.get("region") or DEFAULT_S3_REGION,
    }
    endpoint = credentials.get("endpoint_url")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


@celery_app.task(bind=True, max_retries=3)
def purge_old_traces(self):
    """Enforce Langfuse trace retention across all tenants.

    Traces hold customer prompts/completions; this bounds how long they live.
    Time-based and tenant-agnostic, so it runs once rather than per tenant.
    """
    from app.services.langfuse_admin import purge_traces_older_than

    deleted = purge_traces_older_than()
    logger.info("Trace retention purge removed %d traces", deleted)
    return {"deleted": deleted}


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
        s3_client = await _build_s3_client(db)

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


@celery_app.task(bind=True, base=TenantTask, max_retries=0)
def purge_tenant(self, tenant_id: str):
    """Permanently erase one tenant: Langfuse traces, Qdrant vectors, S3
    objects, and every Postgres row -- staff-triggered from the platform
    console, requiring a typed confirmation on the endpoint side.

    No automatic retries: a retry after a partial purge would re-run
    non-idempotent steps (e.g. a second Langfuse delete-by-tag call, or
    reading S3 rows a first attempt already deleted) against a tenant that's
    already half gone. A failed purge needs a human to look at where it
    stopped, not a silent re-attempt.
    """
    run_async(_purge_tenant(uuid.UUID(tenant_id)))


async def _purge_tenant(tenant_id: uuid.UUID) -> None:
    from qdrant_client import models as qdrant_models
    from sqlalchemy import select

    from app.db.celery_session import get_celery_session_factory, tenant_scoped_session
    from app.models import ChatAttachment, FeedbackAttachment, Tenant
    from app.services.langfuse_admin import purge_tenant_traces
    from app.services.memory import MEMORIES_COLLECTION, _get_qdrant
    from app.services.rag import COLLECTION_NAME as RAG_COLLECTION

    # 1. Langfuse traces first, and let it raise: traces hold customer
    # prompts/completions, and a failure here means erasure is incomplete --
    # better to stop now than delete everything else and lose the ability to
    # retry the one step whose failure actually matters.
    purge_tenant_traces(tenant_id)

    # 2. Qdrant vectors in both collections this tenant could have data in.
    qdrant = _get_qdrant()
    empty_filter = qdrant_models.Filter()
    await qdrant.delete(collection_name=RAG_COLLECTION, points_selector=empty_filter)
    await qdrant.delete(collection_name=MEMORIES_COLLECTION, points_selector=empty_filter)

    # 3. S3 objects -- read attachment rows *before* step 4 cascade-deletes
    # them; once the tenant row is gone, so is our record of what to delete.
    async with tenant_scoped_session() as db:
        s3_client = await _build_s3_client(db)
        if s3_client is not None:
            for model in (ChatAttachment, FeedbackAttachment):
                rows = (await db.execute(select(model))).scalars().all()
                for row in rows:
                    try:
                        s3_client.delete_object(Bucket=row.s3_bucket, Key=row.s3_key)
                    except Exception:
                        logger.exception(
                            "Failed to delete S3 object %s during tenant purge", row.s3_key
                        )

    # 4. Postgres: delete the tenant row itself, unscoped by RLS -- this is a
    # platform-level operation, same as every other query in
    # platform_tenants.py. Every RLS table's tenant_id FK is
    # `ondelete="CASCADE"` at the actual DB constraint level (verified
    # directly against information_schema, not just the model annotations),
    # so this single delete removes this tenant's rows from all ~27
    # tenant-scoped tables, including `secrets` and `tenant_sso_config`.
    factory = get_celery_session_factory()
    async with factory() as db:
        tenant = await db.get(Tenant, tenant_id)
        if tenant is not None:
            await db.delete(tenant)
            await db.commit()

    # 5. Per-tenant encryption keys for crypto-shredding secrets (§4b of
    # enterprise_readiness_plan.md) don't exist yet -- secrets are erased as
    # plain rows by step 4's cascade for now, same as everything else.

    logger.info("Purged tenant %s", tenant_id)
