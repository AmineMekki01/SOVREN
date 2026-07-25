"""Admin system status API — real-time health of a tenant's own data connectors.

Shared infrastructure health (Postgres/Qdrant/Redis) lives at
/platform/status, gated to platform staff -- a customer admin can't act on
that and it leaks details of our backend to them. This endpoint stays scoped
to what a tenant admin can actually see and use: their own knowledge sources
and connectors (both RLS-scoped via DbSession, same as everywhere else).
"""

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import AIAdminUser, DbSession
from app.models import Connector, KnowledgeSource

router = APIRouter(prefix="/admin/status", tags=["admin"])


@router.get("")
async def get_system_status(user: AIAdminUser, db: DbSession) -> dict:
    """Return real-time status of this tenant's data connectors."""
    ks_result = await db.scalars(
        select(KnowledgeSource)
        .options(selectinload(KnowledgeSource.connector))
        .order_by(KnowledgeSource.created_at.desc())
    )
    knowledge_sources = [
        {
            "id": str(ks.id),
            "slug": ks.slug,
            "name": ks.name,
            "source_type": ks.source_type,
            "status": ks.status,
            "chunk_count": ks.chunk_count,
            "last_sync_at": ks.last_sync_at.isoformat() if ks.last_sync_at else None,
            "connector_name": ks.connector.name if ks.connector else None,
        }
        for ks in ks_result.all()
    ]

    conn_result = await db.scalars(
        select(Connector).order_by(Connector.created_at.desc())
    )
    connectors = [
        {
            "id": str(c.id),
            "slug": c.slug,
            "name": c.name,
            "connector_type": c.connector_type,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in conn_result.all()
    ]

    all_ok = all(ks["status"] != "error" for ks in knowledge_sources)

    return {
        "status": "ok" if all_ok else "degraded",
        "knowledge_sources": knowledge_sources,
        "connectors": connectors,
    }
