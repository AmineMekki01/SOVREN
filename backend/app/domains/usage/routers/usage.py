"""Admin token usage analytics API."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, distinct, func, select, text

from app.api.deps import AIAdminUser, AnalystUser, DbSession
from app.models import LLMConnectionModel, Message, TenantCreditPlan, TokenUsage, User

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
    by_provider: list[dict[str, Any]] = Field(default_factory=list)
    unpriced_records: int = 0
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
    actor_type: str
    actor_id: str | None
    agent_slug: str
    model: str
    models: list[str] = Field(default_factory=list)
    display_name: str | None = None
    created_at: str
    call_count: int = 1
    credits: float = 0.0


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def _local_model_display_names(
    db: DbSession, tenant_id: uuid.UUID | None, model_keys: list[str],
) -> dict[str, str]:
    """Resolve tenant-owned local model keys to their editable display labels."""
    if tenant_id is None:
        return {}

    local_model_ids: dict[str, uuid.UUID] = {}
    for model in model_keys:
        if not model.startswith("local:"):
            continue
        try:
            local_model_ids[model] = uuid.UUID(model.removeprefix("local:"))
        except ValueError:
            continue
    if not local_model_ids:
        return {}

    local_rows = await db.execute(
        select(LLMConnectionModel.id, LLMConnectionModel.label).where(
            LLMConnectionModel.tenant_id == tenant_id,
            LLMConnectionModel.id.in_(set(local_model_ids.values())),
        )
    )
    labels_by_id = {row.id: row.label for row in local_rows}
    return {
        model: labels_by_id[model_id]
        for model, model_id in local_model_ids.items()
        if model_id in labels_by_id
    }


@router.get("/summary", response_model=UsageSummary)
async def get_usage_summary(
    user: AnalystUser,
    db: DbSession,
    start_date: str | None = Query(None, description="ISO date string; defaults to start of current month"),
    end_date: str | None = Query(None, description="ISO date string; defaults to now"),
) -> UsageSummary:
    """Get aggregated token usage summary with breakdowns."""
    start = datetime.fromisoformat(start_date) if start_date else _month_start()
    end = datetime.fromisoformat(end_date) if end_date else datetime.now(UTC)

    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, eur_to_credits
    from app.core.tenant_context import get_current_tenant

    billed_cost_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    provider_cost_eur_expr = func.coalesce(
        TokenUsage.provider_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate,
    )
    base_filter = TokenUsage.created_at >= start, TokenUsage.created_at < end

    requests = await db.scalar(
        select(func.count(TokenUsage.id)).where(*base_filter)
    )

    by_agent_rows = await db.execute(
        select(
            TokenUsage.agent_slug,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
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
            TokenUsage.actor_type,
            TokenUsage.actor_id,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
        )
        .outerjoin(User, TokenUsage.user_id == User.id)
        .where(*base_filter)
        .group_by(TokenUsage.user_id, User.email, TokenUsage.actor_type, TokenUsage.actor_id)
        .order_by(text("requests DESC"))
    )
    by_user = [dict(r._mapping) for r in by_user_rows]

    by_model_rows = await db.execute(
        select(
            TokenUsage.model,
            TokenUsage.provider,
            TokenUsage.billing_class,
            TokenUsage.cost_status,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("provider_cost_usd"),
            func.coalesce(func.sum(provider_cost_eur_expr), 0.0).label("provider_cost_eur"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
            func.sum(case((TokenUsage.cost_status == "unpriced", 1), else_=0)).label("unpriced_records"),
        )
        .where(*base_filter)
        .group_by(TokenUsage.model, TokenUsage.provider, TokenUsage.billing_class, TokenUsage.cost_status)
        .order_by(text("requests DESC"))
    )
    by_model = [dict(r._mapping) for r in by_model_rows]

    by_provider_rows = await db.execute(
        select(
            TokenUsage.provider,
            TokenUsage.operation,
            TokenUsage.billing_class,
            TokenUsage.cost_status,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("provider_cost_usd"),
            func.coalesce(func.sum(provider_cost_eur_expr), 0.0).label("provider_cost_eur"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_cost_eur"),
            func.sum(case((TokenUsage.cost_status == "unpriced", 1), else_=0)).label("unpriced_records"),
        )
        .where(*base_filter)
        .group_by(TokenUsage.provider, TokenUsage.operation, TokenUsage.billing_class, TokenUsage.cost_status)
        .order_by(text("requests DESC"))
    )
    by_provider = [
        {
            **dict(row._mapping),
            "credits": eur_to_credits(float(row.billed_cost_eur or 0.0)),
        }
        for row in by_provider_rows
    ]

    tenant_id = get_current_tenant()
    plan = None
    tenant_billed_eur = 0.0
    if tenant_id:
        plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
        tenant_billed_eur = await db.scalar(
            select(func.coalesce(func.sum(billed_cost_expr), 0.0)).where(
                TokenUsage.tenant_id == tenant_id, TokenUsage.created_at >= _month_start()
            )
        )
    credits_used = eur_to_credits(float(tenant_billed_eur or 0.0))
    credits_included = plan.monthly_credits if plan else 0

    if plan and plan.monthly_credits <= 0:
        used_pct = 100.0
    elif credits_included:
        used_pct = round((credits_used / credits_included * 100), 1)
    else:
        used_pct = 0.0
    # Overage cannot be settled or invoiced yet. The migration clears existing
    # flags, and this defensive value prevents a future legacy import from
    # advertising an unsupported unlimited-spend mode.
    overage_enabled = False

    # TokenUsage stores the durable local-model key (local:<UUID>) so a
    # renamed connection cannot corrupt historic metering. That key is not a
    # human-facing model name, however. Resolve it within the current tenant
    # before returning the usage UI, never across tenant boundaries.
    local_model_labels = await _local_model_display_names(
        db, tenant_id, [str(row["model"]) for row in by_model]
    )

    def _row_with_credits(row: dict) -> dict:
        billed_eur = row.pop("billed_eur", 0.0)
        row.pop("cost_usd", None)
        return {**row, "requests": int(row["requests"]), "credits": eur_to_credits(float(billed_eur or 0.0))}

    def _model_row_with_billing_class(row: dict) -> dict:
        model = str(row["model"])
        billing_class = row.get("billing_class")
        cost_status = row.get("cost_status")
        provider = row.get("provider")
        if billing_class == "legacy":
            from app.domains.agents.catalogue import get_entry

            entry = get_entry(model)
            billing_class = (
                "customer_hosted" if model.startswith("local:")
                else "managed" if model == "web_search" or entry is not None
                else "unpriced"
            )
            cost_status = "customer_hosted" if billing_class == "customer_hosted" else "priced" if billing_class == "managed" else "unpriced"
            provider = "customer_hosted" if model.startswith("local:") else "linkup" if model == "web_search" else entry.litellm_model.split("/", 1)[0] if entry else "unknown"
        result = _row_with_credits(row)
        result.update(
            billing_class=billing_class,
            cost_status=cost_status,
            provider=provider,
            unpriced_records=int(row.get("unpriced_records") or (row["requests"] if cost_status == "unpriced" else 0)),
        )
        if model.startswith("local:"):
            result["display_name"] = local_model_labels.get(
                model, "Customer-hosted model (no longer configured)"
            )
        return result

    by_model = [_model_row_with_billing_class(row) for row in by_model]
    unpriced_records = sum(row["unpriced_records"] for row in by_model)

    return UsageSummary(
        total_requests=int(requests or 0),
        by_agent=[_row_with_credits(a) for a in by_agent],
        by_user=[_row_with_credits(u) for u in by_user],
        by_model=by_model,
        by_provider=by_provider,
        unpriced_records=unpriced_records,
        credits_used=credits_used,
        credits_included=credits_included,
        used_pct=used_pct,
        overage_enabled=overage_enabled,
    )


@router.get("/credit-plan", response_model=CreditPlanOut)
async def get_credit_plan(user: AnalystUser, db: DbSession) -> CreditPlanOut:
    from app.core.tenant_context import get_current_tenant

    tenant_id = get_current_tenant()
    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="No credit plan configured for this tenant")
    return CreditPlanOut(
        monthly_credits=plan.monthly_credits,
        alert_threshold_pct=plan.alert_threshold_pct,
        overage_enabled=False,
    )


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
    if body.overage_enabled:
        raise HTTPException(
            status_code=409,
            detail="Overage billing is not available yet. Usage stops at the included credit cap.",
        )
    plan.overage_enabled = False
    await db.commit()
    await db.refresh(plan)
    return plan


@router.get("/timeseries", response_model=list[TimeseriesPoint])
async def get_usage_timeseries(
    user: AnalystUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=365),
    agent_slug: str | None = Query(None),
) -> list[TimeseriesPoint]:
    """Get daily token usage for charting."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = start - timedelta(days=days)

    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, eur_to_credits

    billed_cost_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    filters = [TokenUsage.created_at >= start]
    if agent_slug:
        filters.append(TokenUsage.agent_slug == agent_slug)

    rows = await db.execute(
        select(
            func.date(TokenUsage.created_at).label("date"),
            func.count(TokenUsage.id).label("request_count"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
        )
        .where(*filters)
        .group_by(text("date"))
        .order_by(text("date"))
    )

    return [
        TimeseriesPoint(
            date=str(r.date),
            request_count=int(r.request_count),
            credits=eur_to_credits(float(r.billed_eur or 0.0)),
        )
        for r in rows
    ]


class AdoptionPoint(BaseModel):
    date: str
    agent_slug: str
    active_users: int
    conversations: int


@router.get("/adoption", response_model=list[AdoptionPoint])
async def get_usage_adoption(
    user: AnalystUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=365),
) -> list[AdoptionPoint]:
    """Daily unique active users and conversations touched, per agent --
    the adoption half of the analytics dashboard's leaderboard and trend
    chart."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

    rows = await db.execute(
        select(
            func.date(TokenUsage.created_at).label("date"),
            TokenUsage.agent_slug,
            func.count(distinct(TokenUsage.user_id)).label("active_users"),
            func.count(distinct(TokenUsage.conversation_id)).label("conversations"),
        )
        .where(TokenUsage.created_at >= start)
        .group_by(text("date"), TokenUsage.agent_slug)
        .order_by(text("date"))
    )
    return [
        AdoptionPoint(
            date=str(r.date),
            agent_slug=r.agent_slug,
            active_users=int(r.active_users),
            conversations=int(r.conversations),
        )
        for r in rows
    ]


class AdoptionSummaryPoint(BaseModel):
    agent_slug: str
    active_users: int
    conversations: int


class AdoptionSummary(BaseModel):
    """Period-total reach, per agent -- distinct from /adoption, which is
    grouped by day for the trend chart and would overcount a user active on
    multiple days if summed. tenant_user_count is the reach denominator
    (active, non-deactivated accounts) for the leaderboard's adoption
    score."""
    tenant_user_count: int
    by_agent: list[AdoptionSummaryPoint]


@router.get("/adoption-summary", response_model=AdoptionSummary)
async def get_usage_adoption_summary(
    user: AnalystUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=365),
) -> AdoptionSummary:
    """True period-unique active users and conversations per agent (no
    per-day grouping), plus the tenant's total active headcount -- the
    reach half of the adoption score."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

    rows = await db.execute(
        select(
            TokenUsage.agent_slug,
            func.count(distinct(TokenUsage.user_id)).label("active_users"),
            func.count(distinct(TokenUsage.conversation_id)).label("conversations"),
        )
        .where(TokenUsage.created_at >= start)
        .group_by(TokenUsage.agent_slug)
    )
    tenant_user_count = await db.scalar(select(func.count(User.id)).where(User.is_active.is_(True)))

    return AdoptionSummary(
        tenant_user_count=int(tenant_user_count or 0),
        by_agent=[
            AdoptionSummaryPoint(
                agent_slug=r.agent_slug,
                active_users=int(r.active_users),
                conversations=int(r.conversations),
            )
            for r in rows
        ],
    )


class AgentModelBreakdown(BaseModel):
    agent_slug: str
    model: str
    requests: int
    credits: int


@router.get("/model-breakdown-by-agent", response_model=list[AgentModelBreakdown])
async def get_usage_model_breakdown_by_agent(
    user: AnalystUser,
    db: DbSession,
    start_date: str | None = Query(None, description="ISO date string; defaults to start of current month"),
    end_date: str | None = Query(None, description="ISO date string; defaults to now"),
) -> list[AgentModelBreakdown]:
    """Cross-tab of requests/credits by agent and model -- feeds the
    leaderboard's Top Model column (highest-requests row per agent)."""
    start = datetime.fromisoformat(start_date) if start_date else _month_start()
    end = datetime.fromisoformat(end_date) if end_date else datetime.now(UTC)

    from app.core.config import settings
    from app.core.pricing import COST_MARKUP, eur_to_credits

    billed_cost_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    rows = await db.execute(
        select(
            TokenUsage.agent_slug,
            TokenUsage.model,
            func.count(TokenUsage.id).label("requests"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
        )
        .where(TokenUsage.created_at >= start, TokenUsage.created_at < end)
        .group_by(TokenUsage.agent_slug, TokenUsage.model)
        .order_by(text("requests DESC"))
    )
    return [
        AgentModelBreakdown(
            agent_slug=r.agent_slug,
            model=r.model,
            requests=int(r.requests),
            credits=eur_to_credits(float(r.billed_eur or 0.0)),
        )
        for r in rows
    ]


class ErrorRatePoint(BaseModel):
    date: str
    agent_slug: str
    total: int
    errors: int


@router.get("/error-rate", response_model=list[ErrorRatePoint])
async def get_usage_error_rate(
    user: AnalystUser,
    db: DbSession,
    days: int = Query(30, ge=1, le=365),
) -> list[ErrorRatePoint]:
    """Daily turn counts and failed-turn counts per agent, from
    Message.status/error_category (already written on every turn by
    chat.py's outer exception handler -- see
    docs/superpowers/specs/2026-08-11-error-trace-persistence-design.md).
    Pure read-only aggregation; no new instrumentation."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

    rows = await db.execute(
        select(
            func.date(Message.created_at).label("date"),
            Message.agent_id.label("agent_slug"),
            func.count().label("total"),
            func.sum(case((Message.status == "error", 1), else_=0)).label("errors"),
        )
        .where(
            Message.created_at >= start,
            Message.role == "assistant",
            Message.agent_id.isnot(None),
        )
        .group_by(text("date"), Message.agent_id)
        .order_by(text("date"))
    )
    return [
        ErrorRatePoint(
            date=str(r.date),
            agent_slug=r.agent_slug,
            total=int(r.total),
            errors=int(r.errors),
        )
        for r in rows
    ]


_RETENTION_SQL = """
WITH user_agent_weeks AS (
    SELECT DISTINCT
        user_id,
        agent_slug,
        date_trunc('week', created_at) AS active_week
    FROM token_usage
    WHERE created_at >= :window_start
),
cohorts AS (
    SELECT user_id, agent_slug, MIN(active_week) AS cohort_week
    FROM user_agent_weeks
    GROUP BY user_id, agent_slug
),
offsets AS (
    SELECT
        c.agent_slug,
        c.user_id,
        (EXTRACT(EPOCH FROM (uaw.active_week - c.cohort_week)) / 604800)::int AS weeks_since_first_use
    FROM cohorts c
    JOIN user_agent_weeks uaw
      ON uaw.user_id = c.user_id AND uaw.agent_slug = c.agent_slug
),
cohort_sizes AS (
    SELECT agent_slug, COUNT(DISTINCT user_id) AS cohort_size
    FROM cohorts
    GROUP BY agent_slug
)
SELECT
    o.agent_slug,
    o.weeks_since_first_use,
    COUNT(DISTINCT o.user_id) AS active_count,
    cs.cohort_size
FROM offsets o
JOIN cohort_sizes cs ON cs.agent_slug = o.agent_slug
GROUP BY o.agent_slug, o.weeks_since_first_use, cs.cohort_size
ORDER BY o.agent_slug, o.weeks_since_first_use
"""


class RetentionPoint(BaseModel):
    agent_slug: str
    weeks_since_first_use: int
    retained_pct: float
    cohort_size: int


@router.get("/retention", response_model=list[RetentionPoint])
async def get_usage_retention(
    user: AnalystUser,
    db: DbSession,
    weeks: int = Query(8, ge=1, le=52),
) -> list[RetentionPoint]:
    """Week-over-week cohort retention per agent: of the users who first
    used agent X in a given week, what fraction were still active N weeks
    later. weeks_since_first_use=0 is always 100% by construction (each
    cohort's own first week) -- kept in the response so the frontend curve
    starts at a real data point.

    Raw SQL, not the SQLAlchemy Core expression builder: a multi-CTE cohort
    query reads far more clearly as SQL, and this file already mixes both
    styles (see the text() group-bys elsewhere in this router). Postgres-only
    (date_trunc, EXTRACT(EPOCH ...)) -- SQLite can't run this, which is why
    its test is @pytest.mark.pg and calls this function directly against a
    real Postgres session rather than through the SQLite-backed HTTP client.
    """
    window_start = datetime.now(UTC) - timedelta(weeks=weeks)
    rows = (await db.execute(text(_RETENTION_SQL), {"window_start": window_start})).all()
    return [
        RetentionPoint(
            agent_slug=r.agent_slug,
            weeks_since_first_use=r.weeks_since_first_use,
            cohort_size=r.cohort_size,
            retained_pct=round(r.active_count / r.cohort_size * 100, 1) if r.cohort_size else 0.0,
        )
        for r in rows
    ]


@router.get("/recent", response_model=list[RecentUsageItem])
async def get_recent_usage(
    user: AnalystUser,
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
    from app.core.pricing import COST_MARKUP, CREDIT_VALUE_EUR
    from app.core.tenant_context import get_current_tenant

    billed_cost_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    group_key = func.coalesce(TokenUsage.conversation_id, TokenUsage.id)

    q = (
        select(
            group_key.label("group_id"),
            TokenUsage.agent_slug,
            User.email.label("user_email"),
            TokenUsage.actor_type,
            TokenUsage.actor_id,
            func.max(TokenUsage.created_at).label("created_at"),
            func.count(TokenUsage.id).label("call_count"),
            func.sum(billed_cost_expr).label("billed_eur"),
        )
        .outerjoin(User, TokenUsage.user_id == User.id)
        .group_by(group_key, TokenUsage.agent_slug, User.email, TokenUsage.actor_type, TokenUsage.actor_id)
    )
    if agent_slug:
        q = q.where(TokenUsage.agent_slug == agent_slug)
    if user_id:
        q = q.where(TokenUsage.user_id == user_id)
    if model:
        q = q.where(TokenUsage.model == model)
    q = q.order_by(func.max(TokenUsage.created_at).desc()).limit(limit).offset(offset)

    rows = (await db.execute(q)).all()
    model_keys_by_group: dict[tuple, set[str]] = {}
    group_ids = [row.group_id for row in rows]
    if group_ids:
        model_query = (
            select(
                group_key.label("group_id"),
                TokenUsage.agent_slug,
                User.email.label("user_email"),
                TokenUsage.actor_type,
                TokenUsage.actor_id,
                TokenUsage.model,
            )
            .outerjoin(User, TokenUsage.user_id == User.id)
            .where(group_key.in_(group_ids), TokenUsage.total_tokens > 0)
            .distinct()
        )
        if agent_slug:
            model_query = model_query.where(TokenUsage.agent_slug == agent_slug)
        if user_id:
            model_query = model_query.where(TokenUsage.user_id == user_id)
        if model:
            model_query = model_query.where(TokenUsage.model == model)
        model_rows = (await db.execute(model_query)).all()
        for group_id, agent, email, actor, actor_identifier, model_name in model_rows:
            key = (str(group_id), agent, email, actor, actor_identifier)
            model_keys_by_group.setdefault(key, set()).add(model_name)

    model_keys = sorted({name for names in model_keys_by_group.values() for name in names})
    local_model_labels = await _local_model_display_names(db, get_current_tenant(), model_keys)
    recent_items = []
    for row in rows:
        key = (str(row.group_id), row.agent_slug, row.user_email, row.actor_type, row.actor_id)
        names = sorted(model_keys_by_group.get(key, set()))
        display_names = [local_model_labels.get(name, name) for name in names]
        recent_items.append(RecentUsageItem(
            id=str(row.group_id),
            user_email=row.user_email,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            agent_slug=row.agent_slug,
            model=names[0] if len(names) == 1 else f"{len(names)} models",
            models=display_names,
            display_name=local_model_labels.get(names[0]) if len(names) == 1 else None,
            created_at=row.created_at.isoformat() if row.created_at else "",
            call_count=int(row.call_count),
            credits=round(float(row.billed_eur or 0.0) / CREDIT_VALUE_EUR, 3),
        ))
    return recent_items
