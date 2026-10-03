import uuid
import base64
import binascii
import json
from datetime import datetime, UTC
from typing import Literal

import nh3
from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select, update

from app.api.deps import AIAdminUser, CurrentUser, DbSession
from app.core.tenant_context import get_current_tenant
from app.domains.notifications.services.dispatch import notify_tenant_users
from app.models import AgentSettings, Notification, NotificationPreference, User

router = APIRouter(prefix="/notifications", tags=["notifications"])

# Mirrors the frontend's DOMPurify allow-list in RichTextBody.tsx. Sanitizing
# here too means the stored body is safe for any future reader (email
# digest, another admin screen, a direct API call), not just the one
# component that currently happens to sanitize on render.
_ANNOUNCEMENT_ALLOWED_TAGS = {"p", "strong", "em", "ul", "ol", "li", "br"}
_ANNOUNCEMENT_ALLOWED_ATTRS: dict[str, set[str]] = {}


def _unread_filter():
    now = datetime.now(UTC)
    return and_(
        Notification.read_at.is_(None),
        Notification.resolved_at.is_(None),
        or_(Notification.expires_at.is_(None), Notification.expires_at > now),
    )


def _cursor_for(item: Notification) -> str:
    created_at = item.created_at.replace(tzinfo=UTC) if item.created_at.tzinfo is None else item.created_at
    payload = json.dumps([created_at.isoformat(), str(item.id)], separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        created_at = datetime.fromisoformat(data[0])
        if created_at.tzinfo is None:
            raise ValueError("Cursor timestamp needs a timezone")
        return created_at, uuid.UUID(data[1])
    except (ValueError, TypeError, IndexError, UnicodeDecodeError, binascii.Error) as exc:
        raise HTTPException(status_code=422, detail="Invalid notification cursor") from exc


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    type: str
    priority: str
    action: str
    title: str
    body: str
    agent_slug: str | None
    conversation_id: uuid.UUID | None = None
    read_at: datetime | None
    resolved_at: datetime | None
    expires_at: datetime | None
    created_at: datetime


class NotificationInbox(BaseModel):
    items: list[NotificationOut]
    unread_count: int
    next_cursor: str | None


async def _count_unread(db: DbSession, user_id: uuid.UUID, category: str | None, is_platform_staff: bool) -> int:
    stmt = select(func.count(Notification.id)).where(Notification.user_id == user_id, _unread_filter())
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    elif not is_platform_staff:
        stmt = stmt.where(Notification.category != "platform")
    return int(await db.scalar(stmt) or 0)


def _check_category_access(user: CurrentUser, category: str | None) -> None:
    if category == "platform" and not user.is_platform_staff:
        raise HTTPException(status_code=403, detail="Platform staff access required")


@router.get("/count")
async def notification_count(
    user: CurrentUser, db: DbSession,
    category: Literal["admin", "user", "platform"] | None = Query(None),
) -> dict:
    _check_category_access(user, category)
    return {"unread_count": await _count_unread(db, user.id, category, user.is_platform_staff)}


@router.get("/inbox", response_model=NotificationInbox)
async def notification_inbox(
    user: CurrentUser, db: DbSession,
    category: Literal["admin", "user", "platform"] | None = Query(None),
    unread_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=50),
    cursor: str | None = Query(None, max_length=200),
) -> NotificationInbox:
    _check_category_access(user, category)
    stmt = select(Notification).where(Notification.user_id == user.id)
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    elif not user.is_platform_staff:
        stmt = stmt.where(Notification.category != "platform")
    if unread_only:
        stmt = stmt.where(_unread_filter())
    if cursor:
        created_at, item_id = _decode_cursor(cursor)
        # SQLite's CURRENT_TIMESTAMP stores whole seconds without a fractional
        # suffix, while its DateTime bind renders `.000000`. Normalize both
        # sides so rows sharing a timestamp use the UUID tie-breaker correctly.
        if db.bind is not None and db.bind.dialect.name == "sqlite":
            timestamp_column = func.strftime("%Y-%m-%d %H:%M:%f", Notification.created_at)
            timestamp_value = created_at.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        else:
            timestamp_column = Notification.created_at
            timestamp_value = created_at
        stmt = stmt.where(or_(
            timestamp_column < timestamp_value,
            and_(timestamp_column == timestamp_value, Notification.id < item_id),
        ))
    rows = (await db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit + 1)
    )).all()
    page = rows[:limit]
    return NotificationInbox(
        items=[NotificationOut.model_validate(item) for item in page],
        unread_count=await _count_unread(db, user.id, category, user.is_platform_staff),
        next_cursor=_cursor_for(page[-1]) if len(rows) > limit else None,
    )


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    user: CurrentUser,
    db: DbSession,
    category: Literal["admin", "user", "platform"] | None = Query(None),
    agent_slug: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[Notification]:
    _check_category_access(user, category)
    stmt = select(Notification).where(Notification.user_id == user.id)
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    elif not user.is_platform_staff:
        stmt = stmt.where(Notification.category != "platform")
    if agent_slug is not None:
        stmt = stmt.where(Notification.agent_slug == agent_slug)
    result = await db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).offset(offset)
    )
    return list(result.all())


@router.post("/{notification_id}/read")
async def mark_notification_read(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    notif = await db.scalar(select(Notification).where(
        Notification.id == notification_id,
        Notification.user_id == user.id,
        Notification.tenant_id == user.tenant_id,
    ))
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    if notif.category == "platform" and not user.is_platform_staff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    if notif.read_at is None:
        notif.read_at = datetime.now(UTC)
        await db.commit()
    return {"status": "ok"}


@router.post("/mark-all-read")
async def mark_all_notifications_read(
    user: CurrentUser, db: DbSession,
    category: Literal["admin", "user", "platform"] | None = Query(None),
) -> dict:
    _check_category_access(user, category)
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    elif not user.is_platform_staff:
        stmt = stmt.where(Notification.category != "platform")
    await db.execute(stmt.values(read_at=datetime.now(UTC)))
    await db.commit()
    return {"status": "ok"}


class BroadcastRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    agent_slug: str | None = None

    @field_validator("title", "body")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Cannot be blank")
        return value.strip()


class NotificationPreferencesOut(BaseModel):
    in_app_announcements: bool = True
    email_announcements: bool = False
    email_credit_alerts: bool = True


@router.get("/broadcast/preview")
async def broadcast_preview(user: AIAdminUser, db: DbSession) -> dict:
    recipients = await db.scalar(select(func.count(User.id)).outerjoin(
        NotificationPreference,
        and_(NotificationPreference.user_id == User.id, NotificationPreference.tenant_id == User.tenant_id),
    ).where(
        User.tenant_id == user.tenant_id,
        User.is_active.is_(True),
        or_(NotificationPreference.id.is_(None), NotificationPreference.in_app_announcements.is_(True)),
    ))
    return {"recipients": int(recipients or 0)}


@router.get("/preferences", response_model=NotificationPreferencesOut)
async def get_notification_preferences(user: CurrentUser, db: DbSession) -> NotificationPreferencesOut:
    pref = await db.scalar(select(NotificationPreference).where(
        NotificationPreference.user_id == user.id,
        NotificationPreference.tenant_id == user.tenant_id,
    ))
    if pref is None:
        return NotificationPreferencesOut()
    return NotificationPreferencesOut.model_validate(pref, from_attributes=True)


@router.put("/preferences", response_model=NotificationPreferencesOut)
async def update_notification_preferences(
    body: NotificationPreferencesOut, user: CurrentUser, db: DbSession,
) -> NotificationPreferencesOut:
    pref = await db.scalar(select(NotificationPreference).where(
        NotificationPreference.user_id == user.id,
        NotificationPreference.tenant_id == user.tenant_id,
    ))
    if pref is None:
        pref = NotificationPreference(tenant_id=user.tenant_id, user_id=user.id)
        db.add(pref)
    for key, value in body.model_dump().items():
        setattr(pref, key, value)
    await db.commit()
    return body


@router.post("/broadcast", status_code=status.HTTP_202_ACCEPTED)
async def broadcast_notification(
    body: BroadcastRequest, user: AIAdminUser, db: DbSession,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key", min_length=1, max_length=100),
) -> dict:
    tenant_id = get_current_tenant()
    if body.agent_slug:
        agent = await db.scalar(select(AgentSettings).where(
            AgentSettings.slug == body.agent_slug,
            AgentSettings.is_published.is_(True),
            AgentSettings.visibility == "all",
        ))
        if agent is None:
            raise HTTPException(status_code=422, detail="Choose an agent available to all users")
    clean_body = nh3.clean(
        body.body, tags=_ANNOUNCEMENT_ALLOWED_TAGS, attributes=_ANNOUNCEMENT_ALLOWED_ATTRS,
    )
    if not nh3.clean(clean_body, tags=set()).strip():
        raise HTTPException(status_code=422, detail="Announcement body cannot be empty")
    recipients = await notify_tenant_users(
        tenant_id, type="announcement", title=body.title, body=clean_body,
        agent_slug=body.agent_slug, actor_user_id=user.id, actor_email=user.email,
        idempotency_key=idempotency_key,
    )
    return {"status": "ok", "recipients": len(recipients)}


@router.get("/{notification_id}", response_model=NotificationOut)
async def get_notification(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Notification:
    item = await db.scalar(select(Notification).where(
        Notification.id == notification_id,
        Notification.user_id == user.id,
        Notification.tenant_id == user.tenant_id,
    ))
    if item is None or (item.category == "platform" and not user.is_platform_staff):
        raise HTTPException(status_code=404, detail="Notification not found")
    return item
