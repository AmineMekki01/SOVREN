"""Platform-plane usage analytics: overall and per-tenant token consumption,
so Sovren staff can see COGS exposure across the whole customer base.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select, text

from app.api.deps import PlatformDb, PlatformStaff
from app.core.config import settings
from app.core.pricing import COST_MARKUP, credits_to_eur, eur_to_credits
from app.models import Tenant, TokenUsage

router = APIRouter(prefix="/platform/usage", tags=["platform"])


class PlatformUsageSummary(BaseModel):
    total_tokens: int
    total_cost_usd: float
    total_billed_cost_eur: float = 0.0
    total_requests: int
    input_tokens: int
    output_tokens: int
    credits_used: int = 0
    credits_value_eur: float = 0.0
    unpriced_records: int = 0
    by_tenant: list[dict[str, Any]]
    by_provider: list[dict[str, Any]]
    cache_usage: dict[str, Any] = Field(default_factory=dict)


class PlatformUsageTimeseriesPoint(BaseModel):
    date: str
    total_tokens: int
    total_cost_usd: float
    request_count: int


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@router.get("/summary", response_model=PlatformUsageSummary)
async def get_platform_usage_summary(
    user: PlatformStaff,
    pdb: PlatformDb,
    start_date: str | None = Query(None, description="ISO date string; defaults to start of current month"),
    end_date: str | None = Query(None, description="ISO date string; defaults to now"),
    tenant_id: uuid.UUID | None = Query(None, description="Restrict everything to a single tenant"),
) -> PlatformUsageSummary:
    """Overall token/cost/request totals across every tenant, plus a
    per-tenant breakdown ordered by cost (biggest consumers first)."""
    start = datetime.fromisoformat(start_date) if start_date else _month_start()
    end = datetime.fromisoformat(end_date) if end_date else datetime.now(UTC)

    filters = [TokenUsage.created_at >= start, TokenUsage.created_at < end]
    if tenant_id is not None:
        filters.append(TokenUsage.tenant_id == tenant_id)

    billed_cost_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    provider_cost_eur_expr = func.coalesce(
        TokenUsage.provider_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate,
    )
    total = await pdb.scalar(select(func.coalesce(func.sum(TokenUsage.total_tokens), 0)).where(*filters))
    cost = await pdb.scalar(select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(*filters))
    billed_cost = await pdb.scalar(select(func.coalesce(func.sum(billed_cost_expr), 0.0)).where(*filters))
    requests = await pdb.scalar(select(func.count(TokenUsage.id)).where(*filters))
    input_total = await pdb.scalar(select(func.coalesce(func.sum(TokenUsage.input_tokens), 0)).where(*filters))
    output_total = await pdb.scalar(select(func.coalesce(func.sum(TokenUsage.output_tokens), 0)).where(*filters))
    unpriced_records = await pdb.scalar(
        select(func.count(TokenUsage.id)).where(*filters, TokenUsage.cost_status == "unpriced")
    )
    cache_row = (await pdb.execute(select(
        func.count(case((TokenUsage.cache_read_tokens.is_not(None), 1))).label("reported_calls"),
        func.count(case((TokenUsage.cache_read_tokens.is_(None), 1))).label("unreported_calls"),
        func.coalesce(func.sum(case((TokenUsage.cache_read_tokens.is_not(None), TokenUsage.input_tokens), else_=0)), 0).label("reported_input_tokens"),
        func.coalesce(func.sum(TokenUsage.cache_read_tokens), 0).label("cache_read_tokens"),
        func.coalesce(func.sum(TokenUsage.cache_write_tokens), 0).label("cache_write_tokens"),
        func.coalesce(func.sum(TokenUsage.reasoning_tokens), 0).label("reasoning_tokens"),
    ).where(*filters, TokenUsage.input_tokens > 0))).mappings().one()
    cache_usage = {key: int(value) for key, value in cache_row.items()}
    covered_input = cache_usage["reported_input_tokens"]
    cache_usage["hit_rate_pct"] = round(cache_usage["cache_read_tokens"] / covered_input * 100, 2) if covered_input else None

    by_tenant_rows = await pdb.execute(
        select(
            TokenUsage.tenant_id,
            Tenant.slug.label("tenant_slug"),
            Tenant.name.label("tenant_name"),
            func.coalesce(func.sum(TokenUsage.total_tokens), 0).label("tokens"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("cost"),
            func.coalesce(func.sum(provider_cost_eur_expr), 0.0).label("provider_cost_eur"),
            func.coalesce(func.sum(billed_cost_expr), 0.0).label("billed_eur"),
            func.count(TokenUsage.id).label("requests"),
        )
        .join(Tenant, Tenant.id == TokenUsage.tenant_id)
        .where(*filters)
        .group_by(TokenUsage.tenant_id, Tenant.slug, Tenant.name)
        .order_by(text("cost DESC"))
    )

    def _credits_and_value(billed_eur: float) -> tuple[int, float]:
        credits = eur_to_credits(billed_eur)
        return credits, round(credits_to_eur(credits), 2)

    by_tenant = []
    for tid, slug, name, tokens, cost_, provider_eur, billed_eur, reqs in by_tenant_rows.all():
        tenant_credits, tenant_credits_value_eur = _credits_and_value(float(billed_eur or 0.0))
        by_tenant.append({
            "tenant_id": str(tid),
            "tenant_slug": slug,
            "tenant_name": name,
            "tokens": int(tokens),
            "cost": round(float(cost_), 6),
            "provider_cost_eur": round(float(provider_eur or 0.0), 6),
            "billed_cost_eur": round(float(billed_eur or 0.0), 6),
            "requests": int(reqs),
            "credits": tenant_credits,
            "credits_value_eur": tenant_credits_value_eur,
        })

    by_provider_rows = await pdb.execute(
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
        .where(*filters)
        .group_by(TokenUsage.provider, TokenUsage.operation, TokenUsage.billing_class, TokenUsage.cost_status)
        .order_by(text("requests DESC"))
    )
    by_provider = [dict(row._mapping) for row in by_provider_rows]
    credits_used, credits_value_eur = _credits_and_value(float(billed_cost or 0.0))

    return PlatformUsageSummary(
        total_tokens=int(total or 0),
        total_cost_usd=round(float(cost or 0.0), 6),
        total_billed_cost_eur=round(float(billed_cost or 0.0), 6),
        total_requests=int(requests or 0),
        input_tokens=int(input_total or 0),
        output_tokens=int(output_total or 0),
        credits_used=credits_used,
        credits_value_eur=credits_value_eur,
        unpriced_records=int(unpriced_records or 0),
        by_tenant=by_tenant,
        by_provider=by_provider,
        cache_usage=cache_usage,
    )


@router.get("/timeseries", response_model=list[PlatformUsageTimeseriesPoint])
async def get_platform_usage_timeseries(
    user: PlatformStaff,
    pdb: PlatformDb,
    days: int = Query(30, ge=1, le=365),
    tenant_id: uuid.UUID | None = Query(None, description="Restrict to a single tenant's trend"),
) -> list[PlatformUsageTimeseriesPoint]:
    """Daily token/cost/request totals across every tenant (or just one, if
    tenant_id is given), for charting."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

    filters = [TokenUsage.created_at >= start]
    if tenant_id is not None:
        filters.append(TokenUsage.tenant_id == tenant_id)

    rows = await pdb.execute(
        select(
            func.date(TokenUsage.created_at).label("date"),
            func.coalesce(func.sum(TokenUsage.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0).label("total_cost_usd"),
            func.count(TokenUsage.id).label("request_count"),
        )
        .where(*filters)
        .group_by(text("date"))
        .order_by(text("date"))
    )

    return [
        PlatformUsageTimeseriesPoint(
            date=str(r.date),
            total_tokens=int(r.total_tokens),
            total_cost_usd=round(float(r.total_cost_usd), 6),
            request_count=int(r.request_count),
        )
        for r in rows
    ]
