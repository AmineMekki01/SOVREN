"""Admin audit log API (read-only). Entries are written by app.domains.usage.services.audit
from wherever a sensitive action happens - never created or edited here."""

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.models.audit_log import AuditLog
from app.domains.usage.schemas import AuditLogOut

router = APIRouter(prefix="/admin/audit-log", tags=["admin"])


@router.get("", response_model=list[AuditLogOut])
async def list_audit_log(
    user: AIAdminUser,
    db: DbSession,
    action: str | None = Query(None),
    actor_email: str | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> list[AuditLogOut]:
    """List this tenant's audit trail, most recent first."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_email:
        stmt = stmt.where(AuditLog.actor_email == actor_email)
    stmt = stmt.offset(skip).limit(limit)
    result = await db.scalars(stmt)
    return [AuditLogOut.model_validate(r) for r in result.all()]
