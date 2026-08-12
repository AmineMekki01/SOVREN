import uuid
from datetime import datetime, UTC

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from app.api.deps import CurrentUser, DbSession
from app.models import Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    title: str
    body: str
    read_at: datetime | None
    created_at: datetime


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    user: CurrentUser,
    db: DbSession,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[Notification]:
    result = await db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.all())


@router.post("/{notification_id}/read")
async def mark_notification_read(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    notif = await db.get(Notification, notification_id)
    if notif is None or notif.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    await db.execute(
        update(Notification).where(Notification.id == notification_id).values(read_at=datetime.now(UTC))
    )
    await db.commit()
    return {"status": "ok"}


@router.post("/mark-all-read")
async def mark_all_notifications_read(user: CurrentUser, db: DbSession) -> dict:
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    await db.commit()
    return {"status": "ok"}
