"""Platform-plane endpoints: inbound access requests."""
import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, PlatformStaff
from app.models import AccessRequest
from app.domains.platform.schemas import (
    AccessRequestOut,
    AccessRequestStatus,
    AccessRequestStatusUpdate,
)

router = APIRouter(prefix="/platform/access-requests", tags=["platform"])


@router.get("", response_model=list[AccessRequestOut])
async def list_access_requests(
    user: PlatformStaff,
    db: DbSession,
    status: AccessRequestStatus | None = None,
) -> list[AccessRequest]:
    """Newest first, optionally filtered by status."""
    stmt = select(AccessRequest).order_by(AccessRequest.created_at.desc())
    if status is not None:
        stmt = stmt.where(AccessRequest.status == status)
    return list((await db.execute(stmt)).scalars().all())


@router.patch("/{request_id}", response_model=AccessRequestOut)
async def update_access_request_status(
    request_id: uuid.UUID,
    body: AccessRequestStatusUpdate,
    user: PlatformStaff,
    db: DbSession,
) -> AccessRequest:
    """Move a request through triage: new → contacted → provisioned / declined."""
    row = await db.get(AccessRequest, request_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Access request not found")
    row.status = body.status
    await db.commit()
    await db.refresh(row)
    return row
