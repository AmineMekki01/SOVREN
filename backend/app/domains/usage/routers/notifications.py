import uuid
from datetime import datetime, UTC

from fastapi import APIRouter, HTTPException, status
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
async def list_notifications(user: CurrentUser, db: DbSession) -> list[Notification]:
    result = await db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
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
