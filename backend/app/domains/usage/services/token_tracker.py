import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.pricing import TOOL_COST_USD, estimate_cost
from app.db.session import async_session_factory
from app.models.token_usage import TokenUsage

logger = logging.getLogger(__name__)


async def get_tenant_month_spend(tenant_id: str | uuid.UUID) -> float:
    """Sum this tenant's estimated USD cost for the current calendar month."""
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    async with async_session_factory() as session:
        result = await session.scalar(
            select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(
                TokenUsage.tenant_id == uuid.UUID(str(tenant_id)),
                TokenUsage.created_at >= month_start,
            )
        )
        return float(result or 0.0)


async def record_usage(
    user_id: str | uuid.UUID | None,
    agent_slug: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    conversation_id: str | uuid.UUID | None = None,
) -> None:
    """Persist a token usage record. Fire-and-forget — never raises.

    Args:
        user_id: User UUID (string or uuid). Skips recording if None.
        agent_slug: Agent slug that handled the request.
        model: Model name used for the LLM call.
        input_tokens: Prompt tokens consumed.
        output_tokens: Completion tokens consumed.
        conversation_id: Optional conversation UUID.
    """
    if user_id is None or (input_tokens == 0 and output_tokens == 0):
        return

    try:
        total = input_tokens + output_tokens
        cost = estimate_cost(model, input_tokens, output_tokens)
        uid = uuid.UUID(str(user_id)) if not isinstance(user_id, uuid.UUID) else user_id
        cid = uuid.UUID(str(conversation_id)) if conversation_id else None

        async with async_session_factory() as session:
            session.add(TokenUsage(
                user_id=uid,
                agent_slug=agent_slug,
                conversation_id=cid,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total,
                estimated_cost_usd=cost,
            ))
            await session.commit()
    except Exception:
        logger.exception("Failed to record token usage (agent=%s model=%s)", agent_slug, model)


async def record_tool_usage(
    user_id: str | uuid.UUID | None,
    agent_slug: str,
    tool_name: str,
    conversation_id: str | uuid.UUID | None = None,
) -> None:
    """Persist a flat-rate tool-call cost (e.g. web_search) as a TokenUsage row.

    Fire-and-forget — never raises. No-op for tools with no configured cost.
    """
    cost = TOOL_COST_USD.get(tool_name)
    if user_id is None or not cost:
        return

    try:
        uid = uuid.UUID(str(user_id)) if not isinstance(user_id, uuid.UUID) else user_id
        cid = uuid.UUID(str(conversation_id)) if conversation_id else None

        async with async_session_factory() as session:
            session.add(TokenUsage(
                user_id=uid,
                agent_slug=agent_slug,
                conversation_id=cid,
                model=tool_name,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                estimated_cost_usd=cost,
            ))
            await session.commit()
    except Exception:
        logger.exception("Failed to record tool usage (agent=%s tool=%s)", agent_slug, tool_name)


