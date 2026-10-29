"""Celery task: permanent tenant erasure."""

import logging
import uuid

from app.celery_app import celery_app
from app.core.tenant_task import TenantTask
from app.db.celery_session import run_async
from app.domains.connectors.services.s3_client import build_s3_client

logger = logging.getLogger(__name__)


@celery_app.task(name="app.domains.platform.tasks.sync_model_catalogue")
def sync_model_catalogue():
    """Run the staff-enabled, bounded provider discovery schedule."""
    from app.domains.platform.services.catalogue_discovery import sync_enabled_providers
    return run_async(sync_enabled_providers())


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
    from app.domains.usage.services.langfuse_admin import purge_tenant_traces
    from app.domains.agents.services.memory import MEMORIES_COLLECTION, _get_raw_qdrant
    from app.domains.knowledge.services.qdrant_tenant import TENANT_KEY
    from app.domains.knowledge.services.rag import COLLECTION_NAME as RAG_COLLECTION

    # 1. Langfuse traces first, and let it raise: traces hold customer
    # prompts/completions, and a failure here means erasure is incomplete --
    # better to stop now than delete everything else and lose the ability to
    # retry the one step whose failure actually matters.
    purge_tenant_traces(tenant_id)

    # 2. Qdrant vectors in both collections this tenant could have data in.
    # Filtered explicitly by this function's own tenant_id parameter, on the
    # raw (unwrapped) client, rather than via TenantScopedQdrant's ambient-
    # context filter injection -- a bulk delete this destructive must not
    # depend on Celery having threaded tenant_id through as a keyword arg
    # somewhere else (see TenantTask.__call__, which only picks it up from
    # kwargs). If that ever silently stopped happening, this call would
    # otherwise fall back to an unfiltered, match-all delete.
    raw_qdrant = _get_raw_qdrant()
    tenant_filter = qdrant_models.Filter(
        must=[qdrant_models.FieldCondition(key=TENANT_KEY, match=qdrant_models.MatchValue(value=str(tenant_id)))]
    )
    await raw_qdrant.delete(collection_name=RAG_COLLECTION, points_selector=tenant_filter)
    await raw_qdrant.delete(collection_name=MEMORIES_COLLECTION, points_selector=tenant_filter)

    # 3. S3 objects -- read attachment rows *before* step 4 cascade-deletes
    # them; once the tenant row is gone, so is our record of what to delete.
    async with tenant_scoped_session() as db:
        s3_client = await build_s3_client(db)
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
