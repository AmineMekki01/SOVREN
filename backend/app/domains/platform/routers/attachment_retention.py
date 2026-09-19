"""Sovren-staff controls for tenant attachment retention."""
from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import PlatformDb, PlatformStaff
from app.domains.platform.schemas import PlatformAttachmentRetentionOut
from app.models import ChatAttachment, Tenant, UploadSettings

router = APIRouter(prefix="/platform/attachment-retention", tags=["platform"])


@router.get("", response_model=list[PlatformAttachmentRetentionOut])
async def list_attachment_retention(user: PlatformStaff, db: PlatformDb):
    overdue = (
        select(ChatAttachment.tenant_id, func.count().label("count"))
        .where(ChatAttachment.retention_until <= func.now())
        .group_by(ChatAttachment.tenant_id)
        .subquery()
    )
    rows = await db.execute(
        select(Tenant, UploadSettings, func.coalesce(overdue.c.count, 0))
        .outerjoin(UploadSettings, UploadSettings.tenant_id == Tenant.id)
        .outerjoin(overdue, overdue.c.tenant_id == Tenant.id)
        .order_by(Tenant.name)
    )
    return [
        PlatformAttachmentRetentionOut(
            tenant_id=tenant.id, tenant_name=tenant.name,
            retention_days=settings.retention_days if settings else 30,
            overdue_attachments=count,
        )
        for tenant, settings, count in rows
    ]
