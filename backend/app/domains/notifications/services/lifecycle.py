"""Reconcile transient alert state without changing whether users read it."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.pricing import credits_to_eur
from app.db.celery_session import tenant_scoped_session
from app.domains.usage.services.token_tracker import get_tenant_month_billed_eur
from app.models import Notification, TenantCreditPlan


async def resolve_stale_credit_alerts(tenant_id: uuid.UUID) -> int:
    async with tenant_scoped_session() as db:
        plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
        if plan is None:
            return 0
        if plan.monthly_credits <= 0:
            used_pct = 100.0
        else:
            used_eur = await get_tenant_month_billed_eur(tenant_id)
            cap_eur = credits_to_eur(plan.monthly_credits)
            used_pct = used_eur / cap_eur * 100 if cap_eur else 0.0

        rows = (await db.scalars(select(Notification).where(
            Notification.tenant_id == tenant_id,
            Notification.type.in_(["credit_exhausted", "credit_threshold"]),
            Notification.resolved_at.is_(None),
        ))).all()
        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        count = 0
        for item in rows:
            created_at = item.created_at.replace(tzinfo=UTC) if item.created_at.tzinfo is None else item.created_at
            current_month = created_at >= month_start
            active = current_month and (
                used_pct >= 100 if item.type == "credit_exhausted" else used_pct >= plan.alert_threshold_pct
            )
            if not active:
                item.resolved_at = now
                count += 1
        if count:
            await db.commit()
        return count
