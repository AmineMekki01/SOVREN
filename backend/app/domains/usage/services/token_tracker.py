import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.pricing import (
    COST_MARKUP,
    pricing_table_version,
    TOOL_COST_USD,
    UsagePrice,
    usage_price,
)
from app.db.session import tenant_scoped_session
from app.models.token_usage import TokenUsage

logger = logging.getLogger(__name__)


async def get_tenant_month_billed_eur(tenant_id: str | uuid.UUID) -> float:
    """Sum customer-billed EUR, using each record's saved conversion rate."""
    from app.core.config import settings

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    legacy_cost = (
        TokenUsage.estimated_cost_usd
        * settings.usd_to_eur_rate
        * COST_MARKUP
    )
    billed_cost = func.coalesce(TokenUsage.billed_cost_eur, legacy_cost)
    async with tenant_scoped_session() as session:
        result = await session.scalar(
            select(func.coalesce(func.sum(billed_cost), 0.0)).where(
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
    *,
    message_id: str | uuid.UUID | None = None,
    operation: str = "llm_call",
    provider: str | None = None,
    billing_class: str | None = None,
    cost_status: str | None = None,
    cost_source: str | None = None,
    provider_cost_usd: float | None = None,
    resource_units: float | None = None,
    resource_unit: str = "tokens",
    actor_type: str | None = None,
    actor_id: str | None = None,
    channel: str | None = None,
    run_id: str | None = None,
    cache_read_tokens: int | None = None,
    cache_write_tokens: int | None = None,
    cache_write_tokens_by_ttl: dict[str, int] | None = None,
    reasoning_tokens: int | None = None,
) -> None:
    """Persist one provider operation with identity and price snapshots."""
    from app.core.config import settings
    from app.core.execution_context import current_context
    from app.core.tenant_context import get_current_tenant, reset_current_tenant, set_current_tenant

    ctx = current_context()
    try:
        context_tenant_id = uuid.UUID(str(ctx.tenant_id)) if ctx and ctx.tenant_id else None
    except ValueError:
        logger.error("Provider usage context has an invalid tenant identifier, operation=%s", operation)
        return
    tenant_context_id = get_current_tenant()
    if context_tenant_id and tenant_context_id and context_tenant_id != tenant_context_id:
        logger.error("Provider usage tenant context mismatch, operation=%s provider=%s", operation, provider or model)
        return
    tenant_id = context_tenant_id or tenant_context_id
    if tenant_id is None:
        return

    tenant_token = set_current_tenant(tenant_id) if tenant_context_id is None else None
    try:
        if provider_cost_usd is not None:
            cost_usd = max(float(provider_cost_usd), 0.0)
            price = UsagePrice(
                provider=provider or "unknown",
                billing_class=billing_class or "managed",
                cost_status=cost_status or "priced",
                cost_source=cost_source or "provider_reported",
                estimated_cost_usd=cost_usd,
                pricing_version=pricing_table_version(),
            )
        elif billing_class == "customer_hosted":
            cost_usd = 0.0
            price = UsagePrice(
                provider=provider or "customer_hosted",
                billing_class="customer_hosted",
                cost_status="customer_hosted",
                cost_source=cost_source or "customer_credentials",
                estimated_cost_usd=0.0,
                pricing_version=pricing_table_version(),
            )
        else:
            price = usage_price(
                model, input_tokens, output_tokens, cache_read_tokens=cache_read_tokens,
                cache_write_tokens=cache_write_tokens, cache_write_tokens_by_ttl=cache_write_tokens_by_ttl,
            )
            cost_usd = price.estimated_cost_usd
        resolved_class = billing_class or price.billing_class
        resolved_status = cost_status or price.cost_status
        fx_rate = settings.usd_to_eur_rate
        provider_cost_eur = cost_usd * fx_rate if cost_usd is not None else None
        if resolved_class == "customer_hosted":
            billed_cost_eur = 0.0
        elif resolved_class == "managed" and provider_cost_eur is not None:
            billed_cost_eur = provider_cost_eur * COST_MARKUP
        else:
            billed_cost_eur = None

        total_tokens = max(input_tokens, 0) + max(output_tokens, 0)
        units = resource_units if resource_units is not None else float(total_tokens)
        if units <= 0 and total_tokens == 0 and provider_cost_usd is None:
            return
        resolved_user_id = user_id if user_id is not None else ctx.user_id if ctx else None
        uid = uuid.UUID(str(resolved_user_id)) if resolved_user_id is not None and not isinstance(resolved_user_id, uuid.UUID) else resolved_user_id
        resolved_conversation_id = conversation_id if conversation_id is not None else ctx.conversation_id if ctx else None
        cid = uuid.UUID(str(resolved_conversation_id)) if resolved_conversation_id and not isinstance(resolved_conversation_id, uuid.UUID) else resolved_conversation_id
        resolved_message_id = message_id if message_id is not None else ctx.message_id if ctx else None
        try:
            mid = uuid.UUID(str(resolved_message_id)) if resolved_message_id else None
        except ValueError:
            logger.warning("Ignoring invalid usage message identifier, operation=%s", operation)
            mid = None
        resolved_actor_type = actor_type or (ctx.actor_type if ctx else ("user" if uid else "system"))
        resolved_actor_id = actor_id or (ctx.actor_id if ctx and ctx.actor_id else str(uid) if uid else None)
        resolved_channel = channel or (ctx.channel if ctx else "system")
        resolved_run_id = run_id or (ctx.run_id if ctx else None)

        async with tenant_scoped_session() as session:
            session.add(TokenUsage(
                user_id=uid,
                actor_type=resolved_actor_type,
                actor_id=resolved_actor_id,
                agent_slug=agent_slug or (ctx.agent_slug if ctx else None) or "unknown",
                channel=resolved_channel,
                run_id=resolved_run_id,
                conversation_id=cid or (uuid.UUID(str(ctx.conversation_id)) if ctx and ctx.conversation_id else None),
                message_id=mid,
                operation=operation,
                provider=provider or price.provider,
                billing_class=resolved_class,
                cost_status=resolved_status,
                cost_source=cost_source or price.cost_source,
                resource_units=units,
                resource_unit=resource_unit,
                model=model,
                input_tokens=max(input_tokens, 0),
                output_tokens=max(output_tokens, 0),
                cache_read_tokens=cache_read_tokens,
                cache_write_tokens=cache_write_tokens,
                cache_write_tokens_by_ttl=cache_write_tokens_by_ttl,
                reasoning_tokens=reasoning_tokens,
                total_tokens=total_tokens,
                estimated_cost_usd=cost_usd,
                pricing_version=price.pricing_version,
                pricing_snapshot=price.pricing_snapshot,
                usd_to_eur_rate_snapshot=fx_rate,
                billing_markup_snapshot=COST_MARKUP,
                provider_cost_eur=provider_cost_eur,
                billed_cost_eur=billed_cost_eur,
            ))
            await session.commit()
        if ctx is not None:
            step = {
                "operation": operation,
                "model": model,
                "provider": provider or price.provider,
                "billing_class": resolved_class,
                "cost_status": resolved_status,
                "input_tokens": max(input_tokens, 0),
                "output_tokens": max(output_tokens, 0),
                "cache_read_tokens": cache_read_tokens,
                "cache_write_tokens": cache_write_tokens,
                "reasoning_tokens": reasoning_tokens,
                "provider_cost_eur": provider_cost_eur,
                "billed_cost_eur": billed_cost_eur,
            }
            ctx.usage.add_cost(**step)
            from app.core.tracing import record_cost_step
            record_cost_step(ctx.trace_id, step)
    except Exception:
        logger.exception("Failed to record provider usage (operation=%s model=%s)", operation, model)
    finally:
        if tenant_token is not None:
            reset_current_tenant(tenant_token)


async def record_tool_usage(
    user_id: str | uuid.UUID | None,
    agent_slug: str,
    tool_name: str,
    conversation_id: str | uuid.UUID | None = None,
) -> None:
    """Persist the configured flat-rate cost of a successful tool call."""
    cost = TOOL_COST_USD.get(tool_name)
    await record_usage(
        user_id=user_id,
        agent_slug=agent_slug,
        model=tool_name,
        input_tokens=0,
        output_tokens=0,
        conversation_id=conversation_id,
        operation=tool_name,
        provider="linkup" if tool_name == "web_search" else None,
        billing_class="managed" if cost is not None else "unpriced",
        cost_status="priced" if cost is not None else "unpriced",
        cost_source="provider_rate" if cost is not None else "missing_provider_rate",
        provider_cost_usd=cost,
        resource_units=1.0,
        resource_unit="request",
    )


async def record_unpriced_operation(
    *,
    operation: str,
    provider: str,
    model: str,
    resource_units: float = 1.0,
    resource_unit: str = "request",
) -> None:
    """Record an external operation whose provider rate is not configured."""
    from app.core.execution_context import current_context

    ctx = current_context()
    await record_usage(
        user_id=ctx.user_id if ctx else None,
        agent_slug=ctx.agent_slug if ctx and ctx.agent_slug else "unknown",
        model=model,
        input_tokens=0,
        output_tokens=0,
        conversation_id=ctx.conversation_id if ctx else None,
        operation=operation,
        provider=provider,
        billing_class="unpriced",
        cost_status="unpriced",
        cost_source="missing_provider_rate",
        resource_units=resource_units,
        resource_unit=resource_unit,
    )
