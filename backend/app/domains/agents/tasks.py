"""Celery task: decay stale agent memories and forget the ones that have
faded past relevance.

Reads/writes are needed because _effective_importance (app.domains.agents.services.memory)
only computes a decayed score at read time without persisting it - this task
is what actually applies that decay to the stored importance_score over time,
and removes memories once they've decayed below the point of being useful.
"""

import logging
from datetime import UTC, datetime, timedelta

from app.celery_app import celery_app
from app.db.celery_session import run_async
from app.core.tenant_task import TenantTask

logger = logging.getLogger(__name__)

STALE_AFTER_DAYS = 14
FORGET_FLOOR = 0.05


@celery_app.task(bind=True, max_retries=3)
def decay_stale_memories(self):
    """Dispatcher: fan out one decay task per active tenant."""
    async def _dispatch():
        from app.db.celery_session import iter_active_tenant_ids
        for tid in await iter_active_tenant_ids():
            decay_stale_memories_for_tenant.delay(tenant_id=str(tid))

    run_async(_dispatch())


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def decay_stale_memories_for_tenant(self, tenant_id: str):
    run_async(_decay())


async def _decay():
    from app.db.celery_session import tenant_scoped_session
    from app.models import AgentMemory
    from app.domains.agents.services.memory import _effective_importance, delete_memory
    from sqlalchemy import select

    cutoff = datetime.now(UTC) - timedelta(days=STALE_AFTER_DAYS)

    async with tenant_scoped_session() as db:
        result = await db.execute(
            select(AgentMemory).where(AgentMemory.last_accessed_at <= cutoff)
        )
        stale = result.scalars().all()

        now = datetime.now(UTC)
        decayed_count = 0
        forgotten_count = 0
        for memory in stale:
            effective = _effective_importance(memory, now)
            if effective < FORGET_FLOOR:
                await delete_memory(db, str(memory.id))
                forgotten_count += 1
            else:
                memory.importance_score = effective
                memory.decay_count += 1
                decayed_count += 1

        await db.commit()
        logger.info(
            "Memory decay: %d decayed, %d forgotten (stale_after_days=%d)",
            decayed_count, forgotten_count, STALE_AFTER_DAYS,
        )

MEMORY_SYNC_MAX_ATTEMPTS = 5
MEMORY_SYNC_RETRY_BASE_SECONDS = 15
MEMORY_SYNC_RETRY_CAP_SECONDS = 600
RECONCILE_BATCH_LIMIT = 500
ORPHAN_SCAN_LIMIT = 10000
ORPHAN_GRACE_SECONDS = 600


@celery_app.task(bind=True, base=TenantTask, max_retries=MEMORY_SYNC_MAX_ATTEMPTS)
def sync_agent_memory_vector(self, tenant_id: str, memory_id: str):
    """Project one memory row into Qdrant, recording attempts/errors on the row."""
    outcome = run_async(_project_memory_vector(memory_id))
    if outcome in ("missing", "retry"):
        raise self.retry(
            countdown=min(
                MEMORY_SYNC_RETRY_BASE_SECONDS * (2 ** self.request.retries),
                MEMORY_SYNC_RETRY_CAP_SECONDS,
            )
        )


async def _project_memory_vector(memory_id: str) -> str:
    import uuid

    from app.db.celery_session import tenant_scoped_session
    from sqlalchemy import select

    from app.models import AgentMemory
    from app.domains.agents.services.memory import _sync_memory_to_qdrant

    async with tenant_scoped_session() as db:
        memory = await db.scalar(
            select(AgentMemory).where(AgentMemory.id == uuid.UUID(memory_id))
        )
        if memory is None:
            return "missing"
        if memory.vector_sync_status == "synced" and memory.qdrant_point_id:
            return "synced"

        memory.vector_sync_attempts += 1
        try:
            await _sync_memory_to_qdrant(memory, db)
        except Exception as exc:
            memory.vector_sync_error = f"{type(exc).__name__}: {exc}"[:500]
            exhausted = memory.vector_sync_attempts >= MEMORY_SYNC_MAX_ATTEMPTS
            memory.vector_sync_status = "failed" if exhausted else "pending"
            await db.commit()
            logger.warning(
                "Memory vector projection failed for %s (attempt %d%s)",
                memory_id, memory.vector_sync_attempts,
                ", retries exhausted" if exhausted else "",
            )
            return "failed" if exhausted else "retry"

        memory.vector_sync_status = "synced"
        memory.vector_sync_error = None
        memory.vector_synced_at = datetime.now(UTC)
        await db.commit()
        return "synced"


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def delete_memory_vector(self, tenant_id: str, point_id: str):
    """Durable delete for a point whose row is already gone."""
    deleted = run_async(_delete_memory_vector(point_id))
    if not deleted:
        raise self.retry(countdown=60)


async def _delete_memory_vector(point_id: str) -> bool:
    from qdrant_client import models

    from app.domains.agents.services.memory import MEMORIES_COLLECTION, _get_qdrant

    try:
        await _get_qdrant().delete(
            collection_name=MEMORIES_COLLECTION,
            points_selector=models.PointIdsList(points=[point_id]),
        )
        return True
    except Exception:
        logger.warning("Durable vector delete failed for point %s", point_id, exc_info=True)
        return False


@celery_app.task(bind=True, max_retries=3)
def reconcile_memory_vectors(self):
    """Dispatcher: fan out one reconciliation task per active tenant."""
    async def _dispatch():
        from app.db.celery_session import iter_active_tenant_ids
        for tid in await iter_active_tenant_ids():
            reconcile_memory_vectors_for_tenant.delay(tenant_id=str(tid))

    run_async(_dispatch())


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def reconcile_memory_vectors_for_tenant(self, tenant_id: str, rebuild: bool = False):
    """Repair this tenant's memory projection.

    - Enqueues rows whose projection is pending/failed (or every row when
      rebuild=True, which is how the collection is rebuilt from Postgres).
    - Deletes Qdrant points with no live row, but only once they are older
      than ORPHAN_GRACE_SECONDS so a point can't be swept between an upsert
      and the writer's commit.
    """
    run_async(_reconcile_memory_vectors(rebuild=rebuild))


async def _reconcile_memory_vectors(rebuild: bool = False) -> None:
    from qdrant_client import models
    from sqlalchemy import select, update

    from app.db.celery_session import tenant_scoped_session

    from app.models import AgentMemory
    from app.domains.agents.services.memory import MEMORIES_COLLECTION, _get_qdrant

    enqueued = 0
    orphans_deleted = 0

    async with tenant_scoped_session() as db:
        if rebuild:
            await db.execute(
                update(AgentMemory).values(vector_sync_status="pending")
            )
            await db.commit()
        stmt = select(AgentMemory.id, AgentMemory.tenant_id).where(
            AgentMemory.vector_sync_status != "synced"
        )
        rows = (
            await db.execute(stmt.limit(RECONCILE_BATCH_LIMIT))
        ).all()
        for memory_id, tid in rows:
            try:
                sync_agent_memory_vector.apply_async(
                    kwargs={"tenant_id": str(tid), "memory_id": str(memory_id)},
                    countdown=2,
                )
                enqueued += 1
            except Exception:
                logger.warning(
                    "Reconciler could not enqueue memory %s", memory_id, exc_info=True
                )

        live_ids: set[str] = set()
        for memory_id, point_id in (
            await db.execute(
                select(AgentMemory.id, AgentMemory.qdrant_point_id)
            )
        ).all():
            live_ids.add(str(memory_id))
            if point_id:
                live_ids.add(str(point_id))

    client = _get_qdrant()
    scanned = 0
    orphan_ids: list[str] = []
    offset = None
    while scanned < ORPHAN_SCAN_LIMIT:
        points, offset = await client.scroll(
            collection_name=MEMORIES_COLLECTION,
            limit=256,
            offset=offset,
            with_payload=True,
        )
        if not points:
            break
        scanned += len(points)
        now = datetime.now(UTC)
        for point in points:
            pid = str(point.id)
            if pid in live_ids:
                continue
            created_raw = (point.payload or {}).get("created_at")
            try:
                created = datetime.fromisoformat(created_raw) if created_raw else None
                if created is not None and created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
            except (TypeError, ValueError):
                created = None
            age_ok = created is None or (now - created).total_seconds() > ORPHAN_GRACE_SECONDS
            if age_ok:
                orphan_ids.append(pid)
        if offset is None:
            break

    if orphan_ids:
        try:
            await client.delete(
                collection_name=MEMORIES_COLLECTION,
                points_selector=models.PointIdsList(points=orphan_ids),
            )
            orphans_deleted = len(orphan_ids)
        except Exception:
            logger.warning(
                "Orphan sweep delete failed (%d points)", len(orphan_ids), exc_info=True
            )

    if scanned >= ORPHAN_SCAN_LIMIT:
        logger.warning(
            "Orphan sweep hit scan limit %d; remainder deferred to next run",
            ORPHAN_SCAN_LIMIT,
        )
    logger.info(
        "Memory vector reconciliation: %d re-enqueued, %d orphans deleted, %d points scanned",
        enqueued, orphans_deleted, scanned,
    )
