"""Shared KnowledgeSource status update, used by every sync task
(s3.py, gdrive.py, notion.py) so the "ready" -> "partial" downgrade logic
lives in exactly one place."""

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


async def update_source_status(
    slug: str, chunk_count: int, *, status: str = "ready", error_count: int = 0,
) -> None:
    """Update KnowledgeSource status, chunk_count, and error_count after a sync.

    A requested "ready" status is downgraded to "partial" whenever
    error_count is nonzero -- some items failed to ingest even though the
    sync task itself completed without raising, so the source shouldn't read
    as fully healthy. An explicit "error" status (the whole sync failed)
    passes through unchanged.
    """
    from sqlalchemy import select

    from app.db.celery_session import tenant_scoped_session
    from app.models import KnowledgeSource

    if status == "ready" and error_count > 0:
        status = "partial"

    async with tenant_scoped_session() as db:
        try:
            result = await db.execute(select(KnowledgeSource).where(KnowledgeSource.slug == slug))
            source = result.scalar_one_or_none()
            if source:
                source.status = status
                source.chunk_count = chunk_count
                source.error_count = error_count
                source.last_sync_at = datetime.now(timezone.utc)
                await db.commit()
        except Exception:
            logger.exception("Failed to update source status for %s", slug)
            await db.rollback()
