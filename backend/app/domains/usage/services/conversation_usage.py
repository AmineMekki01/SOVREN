"""Bounded conversation diagnostics using saved counters and historical prices."""
from sqlalchemy import case, func, select

from app.core.pricing import eur_to_credits
from app.models import TokenUsage


def _columns():
    return [
        func.count().label("calls"),
        func.sum(TokenUsage.input_tokens).label("input_tokens"),
        func.sum(TokenUsage.output_tokens).label("output_tokens"),
        func.sum(TokenUsage.cache_read_tokens).label("cache_read_tokens"),
        func.sum(TokenUsage.cache_write_tokens).label("cache_write_tokens"),
        func.sum(TokenUsage.reasoning_tokens).label("reasoning_tokens"),
        func.count(TokenUsage.cache_read_tokens).label("reported_calls"),
        func.sum(case((TokenUsage.cache_read_tokens.is_not(None), TokenUsage.input_tokens), else_=0)).label("reported_input_tokens"),
        func.sum(TokenUsage.billed_cost_eur).label("billed_cost_eur"),
        func.sum(TokenUsage.estimated_cost_usd).label("provider_cost_usd"),
        func.sum(case((TokenUsage.cost_status == "unpriced", 1), else_=0)).label("unpriced_calls"),
    ]


def _summary(row, staff):
    result = dict(row)
    for key in ("calls", "input_tokens", "output_tokens", "reported_calls", "reported_input_tokens", "unpriced_calls"):
        result[key] = int(result.get(key) or 0)
    result["unreported_calls"] = result["calls"] - result["reported_calls"]
    covered = result["reported_input_tokens"]
    result["cache_share_pct"] = round((result["cache_read_tokens"] or 0) * 100 / covered, 2) if covered else None
    cost = result["billed_cost_eur"]
    result["credits"] = eur_to_credits(cost) if cost is not None else None
    if not staff:
        for key in ("billed_cost_eur", "credits", "provider_cost_usd", "unpriced_calls"):
            result.pop(key, None)
    return result


async def conversation_usage(db, tenant_id, conversation_id, *, staff=False):
    filters = (TokenUsage.tenant_id == tenant_id, TokenUsage.conversation_id == conversation_id,
               TokenUsage.resource_unit == "tokens", TokenUsage.input_tokens + TokenUsage.output_tokens > 0)
    rows = (await db.execute(select(TokenUsage.model, *_columns()).where(*filters)
                             .group_by(TokenUsage.model).order_by(TokenUsage.model))).mappings().all()
    total = (await db.execute(select(*_columns()).where(*filters))).mappings().one()
    recent = (await db.scalars(select(TokenUsage).where(*filters)
                              .order_by(TokenUsage.created_at.desc(), TokenUsage.id.desc()).limit(25))).all()
    calls = []
    for row in recent:
        fields = [
            "model", "operation", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
            "cache_write_tokens_by_ttl", "reasoning_tokens",
        ]
        if staff:
            fields += ["cost_status", "cost_source", "billed_cost_eur"]
        detail = {key: getattr(row, key) for key in fields}
        detail.update(id=str(row.id), created_at=row.created_at.isoformat())
        if staff:
            detail["provider_cost_usd"] = row.estimated_cost_usd
        calls.append(detail)
    return {"summary": _summary(total, staff), "by_model": [_summary(row, staff) for row in rows], "recent_calls": calls}
