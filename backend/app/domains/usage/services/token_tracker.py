import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pricing import estimate_cost
from app.db.session import async_session_factory
from app.models.token_budget import TokenBudget
from app.models.token_usage import TokenUsage

logger = logging.getLogger(__name__)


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


async def check_budget(
    user_id: str | uuid.UUID,
    agent_slug: str,
) -> tuple[bool, int, int]:
    """Check if user or agent has exceeded their monthly token budget.

    Args:
        user_id: User UUID
        agent_slug: Agent slug

    Returns:
        Tuple of (exceeded, used_tokens, limit_tokens).
        If no budget is set, returns (False, used, 0).
    """
    uid_str = str(user_id)

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    try:
        async with async_session_factory() as session:
            cost_result = await session.scalar(
                select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(
                    TokenUsage.user_id == uuid.UUID(uid_str),
                    TokenUsage.created_at >= month_start,
                )
            )
            used_cost = float(cost_result or 0.0)

            budgets_result = await session.scalars(
                select(TokenBudget).where(
                    or_(
                        and_(TokenBudget.scope == "user", TokenBudget.scope_id == uid_str),
                        and_(TokenBudget.scope == "user", TokenBudget.scope_id == "*"),
                        and_(TokenBudget.scope == "agent", TokenBudget.scope_id == agent_slug),
                    )
                )
            )
            budgets = {(b.scope, b.scope_id): b for b in budgets_result.all()}
            user_budget = budgets.get(("user", uid_str))
            global_user_budget = budgets.get(("user", "*"))
            agent_budget = budgets.get(("agent", agent_slug))

            if user_budget and used_cost >= user_budget.monthly_cost_limit_usd:
                return True, round(used_cost, 4), user_budget.monthly_cost_limit_usd

            if global_user_budget and used_cost >= global_user_budget.monthly_cost_limit_usd:
                return True, round(used_cost, 4), global_user_budget.monthly_cost_limit_usd

            if agent_budget:
                agent_cost_result = await session.scalar(
                    select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(
                        TokenUsage.agent_slug == agent_slug,
                        TokenUsage.created_at >= month_start,
                    )
                )
                agent_cost = float(agent_cost_result or 0.0)
                if agent_cost >= agent_budget.monthly_cost_limit_usd:
                    return True, round(agent_cost, 4), agent_budget.monthly_cost_limit_usd

            limit = user_budget.monthly_cost_limit_usd if user_budget else (global_user_budget.monthly_cost_limit_usd if global_user_budget else 0)
            return False, round(used_cost, 4), limit
    except Exception:
        logger.exception("Failed to check token budget")
        return False, 0, 0


@dataclass(frozen=True)
class TierAllowance:
    """One metered tier's status for a user this month."""

    exhausted: bool
    used_eur: float
    allowance_eur: float


@dataclass(frozen=True)
class AllowanceStatus:
    """Both metered tiers' status for a user this month.

    Two independent pools, not one -- see app/agents/catalogue.py for why a
    single allowance can't fit the ~10x price range within the metered
    models. Exhausting Plus has no effect on Pro, and vice versa: each tier
    is its own budget with its own price ceiling.
    """

    plus: TierAllowance
    pro: TierAllowance

    def exhausted_for(self, model_id: str) -> bool:
        """Whether the tier THIS model belongs to is exhausted.

        This, not `.plus.exhausted` or `.pro.exhausted` directly, is the check
        that matters at call time: a user who maxed out Plus may still have
        Pro budget left (or vice versa), and an included model is never
        exhausted regardless of either tier's state.
        """
        from app.domains.agents.catalogue import model_tier

        tier = model_tier(model_id)
        if tier == "plus":
            return self.plus.exhausted
        if tier == "pro":
            return self.pro.exhausted
        return False


_EMPTY_TIER = TierAllowance(False, 0.0, 0.0)
_EMPTY_STATUS = AllowanceStatus(_EMPTY_TIER, _EMPTY_TIER)


async def check_premium_allowance(
    user_id: str | uuid.UUID,
    tenant_id: uuid.UUID | None,
) -> AllowanceStatus:
    """Has this user exhausted their Plus and/or Pro allowance this month?

    The allowance is denominated in EUR of *our* provider cost, not tokens,
    because 1M tokens costs $0.33 on the cheapest included model and $26 on
    the most expensive. A cost allowance self-balances across models and caps
    COGS per seat, which is what makes the seat price safe to quote.

    Only metered-model spend counts against either tier. Usage of the
    included default model is unmetered -- its breakeven is well beyond what
    any human reaches in a month.

    An allowance of 0 means unlimited rather than blocked for that tier: a
    tenant with no entitlement configured must not have that tier silently
    switched off.
    """
    from app.domains.agents.catalogue import CATALOGUE, model_tier
    from app.core.config import settings
    from app.models import Tenant

    if tenant_id is None:
        return _EMPTY_STATUS

    plus_ids = [e.id for e in CATALOGUE if model_tier(e.id) == "plus"]
    pro_ids = [e.id for e in CATALOGUE if model_tier(e.id) == "pro"]

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async def _tier_status(session, model_ids: list[str], allowance: float) -> TierAllowance:
        if not model_ids or allowance <= 0:
            return _EMPTY_TIER
        used_usd = await session.scalar(
            select(func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0)).where(
                TokenUsage.user_id == uuid.UUID(str(user_id)),
                TokenUsage.created_at >= month_start,
                TokenUsage.model.in_(model_ids),
            )
        )
        used_eur = float(used_usd or 0.0) * settings.usd_to_eur_rate
        return TierAllowance(used_eur >= allowance, round(used_eur, 4), round(allowance, 2))

    try:
        async with async_session_factory() as session:
            tenant = await session.get(Tenant, tenant_id)
            if tenant is None:
                return _EMPTY_STATUS

            plus = await _tier_status(
                session, plus_ids, float(tenant.plus_allowance_eur_per_seat or 0.0)
            )
            pro = await _tier_status(
                session, pro_ids, float(tenant.pro_allowance_eur_per_seat or 0.0)
            )
            return AllowanceStatus(plus, pro)
    except Exception:
        logger.warning("Premium allowance check failed; allowing", exc_info=True)
        return _EMPTY_STATUS
