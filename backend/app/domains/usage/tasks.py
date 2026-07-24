"""Celery task: Langfuse trace retention."""

import logging

from app.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3)
def purge_old_traces(self):
    """Enforce Langfuse trace retention across all tenants.

    Traces hold customer prompts/completions; this bounds how long they live.
    Time-based and tenant-agnostic, so it runs once rather than per tenant.
    """
    from app.domains.usage.services.langfuse_admin import purge_traces_older_than

    deleted = purge_traces_older_than()
    logger.info("Trace retention purge removed %d traces", deleted)
    return {"deleted": deleted}
