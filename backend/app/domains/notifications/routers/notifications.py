import uuid
from datetime import datetime, UTC

import nh3
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from app.api.deps import AIAdminUser, CurrentUser, DbSession
from app.core.tenant_context import get_current_tenant
from app.domains.notifications.services.dispatch import notify_tenant_users
from app.models import Notification, TenantCreditPlan

router = APIRouter(prefix="/notifications", tags=["notifications"])

_CREDIT_ALERT_TYPES = ("credit_exhausted", "credit_threshold")

# Mirrors the frontend's DOMPurify allow-list in RichTextBody.tsx. Sanitizing
# here too means the stored body is safe for any future reader (email
# digest, another admin screen, a direct API call), not just the one
# component that currently happens to sanitize on render.
_ANNOUNCEMENT_ALLOWED_TAGS = {"p", "strong", "em", "ul", "ol", "li", "br"}
_ANNOUNCEMENT_ALLOWED_ATTRS = {"*": {"style"}}


async def _current_used_pct_and_threshold(db: DbSession, tenant_id: uuid.UUID) -> tuple[float, int] | None:
    """Live used_pct for `tenant_id` plus its configured alert threshold,
    computed the same way chat.py's enforcement does -- the one source of
    truth both places must agree on. None when there's no plan to check
    against: that's "can't verify", not "no longer active", so callers must
    leave those alerts alone rather than guess."""
    from app.core.config import settings
    from app.core.pricing import credits_to_eur, usd_cost_to_billed_eur
    from app.domains.usage.services.token_tracker import get_tenant_month_spend

    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    if plan is None:
        return None
    if plan.monthly_credits <= 0:
        return 100.0, plan.alert_threshold_pct

    used_usd = await get_tenant_month_spend(tenant_id)
    used_eur = usd_cost_to_billed_eur(used_usd, settings.usd_to_eur_rate)
    cap_eur = credits_to_eur(plan.monthly_credits)
    used_pct = (used_eur / cap_eur * 100) if cap_eur else 0.0
    return used_pct, plan.alert_threshold_pct


async def _resolve_stale_credit_alerts(db: DbSession, notifications: list[Notification]) -> None:
    """Auto-mark a credit alert read once the state it describes is no
    longer true.

    An alert was accurate when it fired, but nothing ever re-checks it
    afterward -- if a tenant's real usage drops back down (plan raised,
    month rolled over, or the underlying number was wrong at write time for
    any reason), the notification just sits there claiming something false
    indefinitely. This makes the list self-correcting instead of trusting
    whatever was true at send time forever.
    """
    unread_credit_alerts = [
        n for n in notifications if n.type in _CREDIT_ALERT_TYPES and n.read_at is None
    ]
    if not unread_credit_alerts:
        return

    tenant_ids = {n.tenant_id for n in unread_credit_alerts}
    live_by_tenant = {tid: await _current_used_pct_and_threshold(db, tid) for tid in tenant_ids}

    stale_ids = []
    for n in unread_credit_alerts:
        live = live_by_tenant[n.tenant_id]
        if live is None:
            continue
        used_pct, threshold = live
        still_active = used_pct >= 100 if n.type == "credit_exhausted" else used_pct >= threshold
        if not still_active:
            stale_ids.append(n.id)
            n.read_at = datetime.now(UTC)

    if stale_ids:
        await db.execute(
            update(Notification).where(Notification.id.in_(stale_ids)).values(read_at=datetime.now(UTC))
        )
        await db.commit()


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    type: str
    title: str
    body: str
    agent_slug: str | None
    conversation_id: uuid.UUID | None = None
    read_at: datetime | None
    created_at: datetime


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    user: CurrentUser,
    db: DbSession,
    category: str | None = Query(None),
    agent_slug: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    if agent_slug is not None:
        stmt = stmt.where(Notification.agent_slug == agent_slug)
    result = await db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit).offset(offset))
    items = list(result.all())
    await _resolve_stale_credit_alerts(db, items)
    return items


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
async def mark_all_notifications_read(
    user: CurrentUser, db: DbSession, category: str | None = Query(None),
) -> dict:
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if category is not None:
        stmt = stmt.where(Notification.category == category)
    await db.execute(stmt.values(read_at=datetime.now(UTC)))
    await db.commit()
    return {"status": "ok"}


class BroadcastRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    agent_slug: str | None = None


@router.post("/broadcast", status_code=status.HTTP_202_ACCEPTED)
async def broadcast_notification(body: BroadcastRequest, user: AIAdminUser) -> dict:
    tenant_id = get_current_tenant()
    clean_body = nh3.clean(
        body.body, tags=_ANNOUNCEMENT_ALLOWED_TAGS, attributes=_ANNOUNCEMENT_ALLOWED_ATTRS,
    )
    recipients = await notify_tenant_users(
        tenant_id, type="announcement", title=body.title, body=clean_body, agent_slug=body.agent_slug,
    )
    return {"status": "ok", "recipients": len(recipients)}
