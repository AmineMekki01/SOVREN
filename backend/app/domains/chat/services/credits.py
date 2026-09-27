"""Tenant credit-plan enforcement, shared by the SSE (chat.py) and WebSocket
(ws.py) chat entry points.

Both need the same look-up/reserve/release sequence before running an agent
-- without a shared helper, one path can silently drift out of sync with the
other (the WS deep-research path had no credit check at all until this
module was extracted to close that gap).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select, update

from app.core.config import settings as app_settings
from app.core.pricing import TOOL_COST_USD, credits_to_eur, estimate_message_cost_usd, usd_cost_to_billed_eur
from app.db.session import tenant_scoped_session
from app.domains.usage.services.credit_alerts import send_credit_alert
from app.domains.usage.services.token_tracker import get_tenant_month_billed_eur

logger = logging.getLogger(__name__)


async def get_tenant_credit_plan(tenant_id):
    from app.models import TenantCreditPlan

    async with tenant_scoped_session() as session:
        return await session.scalar(
            select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id)
        )


async def reserve_tenant_credit(tenant_id, used_eur: float, estimate_eur: float, cap_eur: float) -> bool:
    """Atomically claim `estimate_eur` of headroom against the tenant's cap,
    counting every other request's still-in-flight reservation alongside
    this month's already-recorded spend.

    Real usage isn't recorded until a request finishes streaming, so two
    concurrent requests reading the same pre-write `used_eur` would
    otherwise both pass the same cutoff check. The WHERE clause here runs
    server-side as part of the UPDATE, so two concurrent calls can't both
    see the same pre-update reserved_eur -- exactly one of them (at most)
    gets the row. Caller must release via release_tenant_credit_reservation
    exactly once per successful (True) reservation, in a finally block.
    """
    from app.models import TenantCreditPlan

    async with tenant_scoped_session() as session:
        result = await session.execute(
            update(TenantCreditPlan)
            .where(
                TenantCreditPlan.tenant_id == tenant_id,
                used_eur + TenantCreditPlan.reserved_eur + estimate_eur <= cap_eur,
            )
            .values(reserved_eur=TenantCreditPlan.reserved_eur + estimate_eur)
        )
        await session.commit()
    return result.rowcount > 0


async def release_tenant_credit_reservation(tenant_id, estimate_eur: float) -> None:
    """Release a reservation made by reserve_tenant_credit.

    Never raises -- called from a finally block during response streaming,
    and a lost release just makes this tenant's headroom look estimate_eur
    smaller than reality until the real usage row lands; it must never
    itself break the response being streamed back.
    """
    from app.models import TenantCreditPlan

    try:
        async with tenant_scoped_session() as session:
            await session.execute(
                update(TenantCreditPlan)
                .where(TenantCreditPlan.tenant_id == tenant_id)
                .values(reserved_eur=TenantCreditPlan.reserved_eur - estimate_eur)
            )
            await session.commit()
    except Exception:
        logger.exception("Failed to release credit reservation for tenant %s", tenant_id)


async def maybe_alert_threshold(plan, used_pct: float) -> None:
    from app.models import TenantCreditPlan

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async with tenant_scoped_session() as session:
        result = await session.execute(
            update(TenantCreditPlan)
            .where(
                TenantCreditPlan.id == plan.id,
                or_(TenantCreditPlan.threshold_alerted_at.is_(None), TenantCreditPlan.threshold_alerted_at < month_start),
            )
            .values(threshold_alerted_at=now)
        )
        await session.commit()
    if result.rowcount == 0:
        return
    from app.domains.agents.background import spawn_background
    spawn_background(send_credit_alert(
        plan.tenant_id, type="credit_threshold",
        title=f"{round(used_pct)}% of Sovren credits used",
        body=f"Your organization has used {round(used_pct)}% of its monthly Sovren credits.",
    ))


async def maybe_alert_cutoff(plan) -> None:
    from app.models import TenantCreditPlan

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    async with tenant_scoped_session() as session:
        result = await session.execute(
            update(TenantCreditPlan)
            .where(
                TenantCreditPlan.id == plan.id,
                or_(TenantCreditPlan.cutoff_alerted_at.is_(None), TenantCreditPlan.cutoff_alerted_at < month_start),
            )
            .values(cutoff_alerted_at=now)
        )
        await session.commit()
    if result.rowcount == 0:
        return
    from app.domains.agents.background import spawn_background
    spawn_background(send_credit_alert(
        plan.tenant_id, type="credit_exhausted",
        title="Sovren credits exhausted",
        body=(
            "Your organization has used 100% of its monthly Sovren credits. "
            "Further messages are blocked until next month's renewal."
        ),
    ))


@dataclass
class CreditCheckResult:
    hard_blocked: bool
    reserved_eur: float | None
    plan: object | None


BLOCKED_MESSAGE = (
    "Your organization has used all of its included Sovren credits for this "
    "billing period. An admin has been notified. Wait for next month's "
    "renewal or contact them about your plan."
)


def estimate_reservation_eur(
    model: str,
    *,
    mode: str = "quick",
    calls: int = 1,
    web_search_calls: int = 0,
) -> float:
    """Estimate the EUR reservation for typical model and search calls."""
    provider_cost_usd = estimate_message_cost_usd(model, mode) * max(calls, 0)
    provider_cost_usd += TOOL_COST_USD.get("web_search", 0.0) * max(web_search_calls, 0)
    return usd_cost_to_billed_eur(provider_cost_usd, app_settings.usd_to_eur_rate)


async def check_and_reserve_credit(tenant_id, estimate_eur: float) -> CreditCheckResult:
    """Look up the tenant's credit plan and either hard-block or atomically
    reserve `estimate_eur` of included-cap headroom before the caller does
    any real (expensive) work.

    Every chat entry point that runs an agent must call this before doing
    so, and must release the reservation (via release_tenant_credit_reservation)
    in a finally block once the run finishes.
    """
    if tenant_id is None:
        return CreditCheckResult(hard_blocked=False, reserved_eur=None, plan=None)

    plan = await get_tenant_credit_plan(tenant_id)
    if not plan:
        return CreditCheckResult(hard_blocked=False, reserved_eur=None, plan=None)

    used_eur = await get_tenant_month_billed_eur(tenant_id)
    cap_eur = credits_to_eur(plan.monthly_credits)
    used_pct = 100.0 if plan.monthly_credits <= 0 else (used_eur / cap_eur * 100)

    hard_blocked = False
    reserved_eur = None
    if plan.monthly_credits <= 0:
        hard_blocked = True
    else:
        # Overage is unavailable until the platform has a settlement ledger.
        # Enforce the included cap even for legacy rows that previously had
        # overage_enabled=True.
        if await reserve_tenant_credit(tenant_id, used_eur, estimate_eur, cap_eur):
            reserved_eur = estimate_eur
        else:
            hard_blocked = True

    if hard_blocked or used_pct >= 100:
        await maybe_alert_cutoff(plan)
    elif used_pct >= plan.alert_threshold_pct:
        await maybe_alert_threshold(plan, used_pct)

    return CreditCheckResult(hard_blocked=hard_blocked, reserved_eur=reserved_eur, plan=plan)
