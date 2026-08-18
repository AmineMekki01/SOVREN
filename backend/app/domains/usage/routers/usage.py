"""Admin token usage analytics API."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import distinct, func, select, text

from app.api.deps import AIAdminUser, DbSession
from app.models import TenantCreditPlan, TokenUsage, User

router = APIRouter(prefix="/admin/usage", tags=["admin"])


class UsageSummary(BaseModel):
    """Tenant-facing usage shape. Unlike the old flat platform+seat pricing,
    the Sovren-credit system bills tenants directly on token cost, so credit
    consumption is surfaced here rather than hidden -- it IS their bill now.
    See PlatformStaff's own cross-tenant COGS view
    (app/domains/platform/routers/tenants.py) for the internal margin view."""
    total_requests: int
    by_agent: list[dict[str, Any]]
    by_user: list[dict[str, Any]]
    by_model: list[dict[str, Any]]
    credits_used: int = 0
    credits_included: int = 0
    used_pct: float = 0.0
    overage_enabled: bool = False


class CreditPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    monthly_credits: int
    alert_threshold_pct: int
    overage_enabled: bool


class CreditPlanUpdate(BaseModel):
    monthly_credits: int = Field(ge=0)
    alert_threshold_pct: int = Field(default=80, ge=1, le=100)
    overage_enabled: bool = False


class TimeseriesPoint(BaseModel):
    date: str
    request_count: int
    credits: int = 0


class RecentUsageItem(BaseModel):
    id: str
    user_email: str | None
    agent_slug: str
    model: str
    created_at: str
    call_count: int = 1
    credits: int = 0


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@router.get("/summary", response_model=UsageSummary)
async def get_usage_summary(
    user: AIAdminUser,
    db: DbSession,
    start_date: str | None = Query(None, description="ISO date string; defaults to start of current month"),
    end_date: str | None = Query(None, description="ISO date string; defaults to now"),
) -> UsageSummary:
    """Get aggregated token usage summary with breakdowns."""
    start = datetime.fromisoformat(start_date) if start_date else _month_start()
    end = datetime.fromisoformat(end_date) if end_date else datetime.now(UTC)

    base_filter = TokenUsage.created_at >= start, TokenUsage.created_at < end

    requests = await db.scalar(
        select(func.count(TokenUsage.id)).where(*base_filter)
    )

    by_agent_rows = await db.execute(
        select(
            TokenUsage.agent_slug,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("cost_usd"),
        )
        .where(*base_filter)
        .group_by(TokenUsage.agent_slug)
        .order_by(text("requests DESC"))
    )
    by_agent = [dict(r._mapping) for r in by_agent_rows]

    by_user_rows = await db.execute(
        select(
            TokenUsage.user_id,
            User.email.label("user_email"),
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("cost_usd"),
        )
        .outerjoin(User, TokenUsage.user_id == User.id)
        .where(*base_filter)
        .group_by(TokenUsage.user_id, User.email)
        .order_by(text("requests DESC"))
    )
    by_user = [dict(r._mapping) for r in by_user_rows]

    by_model_rows = await db.execute(
        select(
            TokenUsage.model,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("cost_usd"),
        )
        .where(*base_filter)
        .group_by(TokenUsage.model)
        .order_by(text("requests DESC"))
    )
    by_model = [dict(r._mapping) for r in by_model_rows]

    from app.core.config import settings
    from app.core.pricing import usd_cost_to_credits
    from app.core.tenant_context import get_current_tenant

    fx = settings.usd_to_eur_rate
    tenant_id = get_current_tenant()
    plan = None
    tenant_spend_usd = 0.0
    if tenant_id:
        plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
        tenant_spend_usd = await db.scalar(
            select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(
                TokenUsage.tenant_id == tenant_id, TokenUsage.created_at >= _month_start()
            )
        )
    credits_used = usd_cost_to_credits(float(tenant_spend_usd or 0.0), fx)
    credits_included = plan.monthly_credits if plan else 0

    if plan and plan.monthly_credits <= 0:
        used_pct = 100.0
    elif credits_included:
        used_pct = round((credits_used / credits_included * 100), 1)
    else:
        used_pct = 0.0
    overage_enabled = plan.overage_enabled if plan else False

    def _row_with_credits(row: dict) -> dict:
        cost_usd = row.pop("cost_usd")
        return {**row, "requests": int(row["requests"]), "credits": usd_cost_to_credits(float(cost_usd), fx)}

    return UsageSummary(
        total_requests=int(requests or 0),
        by_agent=[_row_with_credits(a) for a in by_agent],
        by_user=[_row_with_credits(u) for u in by_user],
        by_model=[_row_with_credits(m) for m in by_model],
        credits_used=credits_used,
        credits_included=credits_included,
        used_pct=used_pct,
        overage_enabled=overage_enabled,
    )


@router.get("/credit-plan", response_model=CreditPlanOut)
async def get_credit_plan(user: AIAdminUser, db: DbSession) -> TenantCreditPlan:
    from app.core.tenant_context import get_current_tenant

    tenant_id = get_current_tenant()
    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="No credit plan configured for this tenant")
    return plan


@router.put("/credit-plan", response_model=CreditPlanOut)
async def update_credit_plan(body: CreditPlanUpdate, user: AIAdminUser, db: DbSession) -> TenantCreditPlan:
    from app.core.tenant_context import get_current_tenant

    tenant_id = get_current_tenant()
    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    if plan is None:
        plan = TenantCreditPlan(tenant_id=tenant_id, monthly_credits=body.monthly_credits)
        db.add(plan)
    plan.monthly_credits = body.monthly_credits
    plan.alert_threshold_pct = body.alert_threshold_pct
    plan.overage_enabled = body.overage_enabled
    await db.commit()
    await db.refresh(plan)
    return plan


@router.get("/timeseries", response_model=list[TimeseriesPoint])
async def get_usage_timeseries(
    user: AIAdminUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=365),
    agent_slug: str | None = Query(None),
) -> list[TimeseriesPoint]:
    """Get daily token usage for charting."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    from datetime import timedelta
    start = start - timedelta(days=days)

    filters = [TokenUsage.created_at >= start]
    if agent_slug:
        filters.append(TokenUsage.agent_slug == agent_slug)

    rows = await db.execute(
        select(
            func.date(TokenUsage.created_at).label("date"),
            func.count(TokenUsage.id).label("request_count"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("cost_usd"),
        )
        .where(*filters)
        .group_by(text("date"))
        .order_by(text("date"))
    )

    from app.core.config import settings
    from app.core.pricing import usd_cost_to_credits

    fx = settings.usd_to_eur_rate

    return [
        TimeseriesPoint(
            date=str(r.date),
            request_count=int(r.request_count),
            credits=usd_cost_to_credits(float(r.cost_usd), fx),
        )
        for r in rows
    ]


@router.get("/recent", response_model=list[RecentUsageItem])
async def get_recent_usage(
    user: AIAdminUser,
    db: DbSession,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    agent_slug: str | None = Query(None),
    user_id: uuid.UUID | None = Query(None),
    model: str | None = Query(None),
) -> list[RecentUsageItem]:
    """Recent activity, grouped by conversation rather than by raw LLM call.

    A single workflow-driven exchange can trigger many real calls (retrieve,
    reflect, multi-step reasoning) -- listing each one as its own row reads
    as "why was this agent called 11 times?" rather than the one real
    conversation it actually was. Calls with no conversation_id (rare --
    non-chat usage) fall back to grouping by their own id, so they never
    collapse into each other.
    """
    from app.core.config import settings
    from app.core.pricing import usd_cost_to_credits

    group_key = func.coalesce(TokenUsage.conversation_id, TokenUsage.id)

    q = (
        select(
            group_key.label("group_id"),
            TokenUsage.agent_slug,
            User.email.label("user_email"),
            func.max(TokenUsage.created_at).label("created_at"),
            func.count(TokenUsage.id).label("call_count"),
            func.sum(TokenUsage.estimated_cost_usd).label("cost_usd"),
            func.max(TokenUsage.model).label("a_model"),
            func.count(distinct(TokenUsage.model)).label("model_count"),
        )
        .outerjoin(User, TokenUsage.user_id == User.id)
        .group_by(group_key, TokenUsage.agent_slug, User.email)
    )
    if agent_slug:
        q = q.where(TokenUsage.agent_slug == agent_slug)
    if user_id:
        q = q.where(TokenUsage.user_id == user_id)
    if model:
        q = q.where(TokenUsage.model == model)
    q = q.order_by(func.max(TokenUsage.created_at).desc()).limit(limit).offset(offset)

    rows = await db.execute(q)
    fx = settings.usd_to_eur_rate
    return [
        RecentUsageItem(
            id=str(r.group_id),
            user_email=r.user_email,
            agent_slug=r.agent_slug,
            model=r.a_model if r.model_count == 1 else f"{r.model_count} models",
            created_at=r.created_at.isoformat() if r.created_at else "",
            call_count=int(r.call_count),
            credits=usd_cost_to_credits(float(r.cost_usd or 0.0), fx),
        )
        for r in rows
    ]
