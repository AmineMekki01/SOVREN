"""Admin token usage analytics API."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select, text

from app.api.deps import AIAdminUser, DbSession
from app.models import TokenUsage, User

router = APIRouter(prefix="/admin/usage", tags=["admin"])


class UsageSummary(BaseModel):
    """Tenant-facing usage shape. Deliberately excludes token counts and
    cost -- tenants are billed a flat platform+seat price, not per-token, so
    surfacing our internal token/cost figures would expose margin and invite
    scrutiny of a number that isn't actually their bill. See PlatformStaff's
    own cross-tenant COGS view (app/domains/platform/routers/tenants.py) for
    where that data legitimately belongs."""
    total_requests: int
    by_agent: list[dict[str, Any]]
    by_user: list[dict[str, Any]]
    by_model: list[dict[str, Any]]


class TimeseriesPoint(BaseModel):
    date: str
    request_count: int


class RecentUsageItem(BaseModel):
    id: str
    user_email: str | None
    agent_slug: str
    model: str
    created_at: str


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
        )
        .where(*base_filter)
        .group_by(TokenUsage.model)
        .order_by(text("requests DESC"))
    )
    by_model = [dict(r._mapping) for r in by_model_rows]

    return UsageSummary(
        total_requests=int(requests or 0),
        by_agent=[{**a, "requests": int(a["requests"])} for a in by_agent],
        by_user=[{**u, "requests": int(u["requests"])} for u in by_user],
        by_model=[{**m, "requests": int(m["requests"])} for m in by_model],
    )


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
        )
        .where(*filters)
        .group_by(text("date"))
        .order_by(text("date"))
    )

    return [
        TimeseriesPoint(
            date=str(r.date),
            request_count=int(r.request_count),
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
) -> list[RecentUsageItem]:
    """Get paginated recent token usage records."""
    q = select(TokenUsage, User.email.label("user_email")).outerjoin(
        User, TokenUsage.user_id == User.id
    )
    if agent_slug:
        q = q.where(TokenUsage.agent_slug == agent_slug)
    q = q.order_by(TokenUsage.created_at.desc()).limit(limit).offset(offset)

    rows = await db.execute(q)
    return [
        RecentUsageItem(
            id=str(r.TokenUsage.id),
            user_email=r.user_email,
            agent_slug=r.TokenUsage.agent_slug,
            model=r.TokenUsage.model,
            created_at=r.TokenUsage.created_at.isoformat() if r.TokenUsage.created_at else "",
        )
        for r in rows
    ]
