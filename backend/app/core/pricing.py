"""Model pricing lookup for cost estimation (USD per 1K tokens)."""

import logging

from app.domains.agents.catalogue import get_entry

logger = logging.getLogger(__name__)

_warned: set[str] = set()

CREDIT_VALUE_EUR = 0.01
MIN_CONTRACT_PRICE_EUR = 150.0
"""Floor for a real, negotiated contract -- below this, a sales-assisted
account likely doesn't clear the cost of landing and supporting it. Zero
stays valid separately (see TenantBillingUpdate validation): it means "no
contract negotiated yet", not "the cheapest possible plan"."""
TOOL_COST_USD = {
    "web_search": 0.006,
}
COST_MARKUP = 2.0
"""Tenants are billed 2x real provider cost (~50% gross margin before any
unused-allowance headroom). Applied once, here, in usd_cost_to_billed_eur --
every credit-debit path (enforcement, dashboards) must route through it so
what blocks a conversation matches what a tenant's usage page shows as
"used". Never applied to eur_to_credits, which is the sell side: a
tenant's contract price buys credits at face value, 1 credit = EUR 0.01."""

TYPICAL_MESSAGE_INPUT_TOKENS = 800
TYPICAL_MESSAGE_OUTPUT_TOKENS = 400

REASONING_OUTPUT_MULTIPLIER = {"quick": 1.0, "mid": 1.24, "deep": 2.78}
"""How much more output a reasoning-capable model produces at each mode,
relative to quick, on top of its baseline output tokens. Measured live
against gpt-5.6-luna on a representative reasoning-heavy prompt
(2026-08-13) and applied uniformly to every model that declares
supports_reasoning_effort, since they share the same litellm
reasoning_effort mechanism -- real per-model multipliers will vary somewhat
from this reference measurement."""

def eur_to_credits(eur: float) -> int:
    """Convert a EUR amount into whole Sovren credits, rounded to the nearest credit."""
    return round(eur / CREDIT_VALUE_EUR)


def credits_to_eur(credits: int) -> float:
    """Convert a whole-credit amount into its EUR value."""
    return round(credits * CREDIT_VALUE_EUR, 6)


def usd_cost_to_billed_eur(usd: float, fx_rate: float) -> float:
    """Convert real USD provider cost into the marked-up EUR amount actually
    billed against a tenant's credit allowance."""
    return usd * fx_rate * COST_MARKUP


def usd_cost_to_credits(usd: float, fx_rate: float) -> int:
    """Convert a USD cost (as tracked on TokenUsage.estimated_cost_usd) into
    Sovren credits actually debited from a tenant's allowance -- i.e. real
    cost marked up via usd_cost_to_billed_eur, then priced at
    CREDIT_VALUE_EUR per credit."""
    return eur_to_credits(usd_cost_to_billed_eur(usd, fx_rate))


def usd_cost_to_fractional_credits(usd: float, fx_rate: float) -> float:
    """Return the billed credit amount without hiding sub-credit usage.

    Use this for a single request or conversation in the UI. Cap checks use
    currency directly, while monthly summaries may intentionally show whole
    credits for a compact allowance view.
    """
    return round(usd_cost_to_billed_eur(usd, fx_rate) / CREDIT_VALUE_EUR, 3)


def _lookup_pricing(model: str) -> tuple[float, float]:
    """Return (input_per_1k, output_per_1k). Zeroes if the model is unpriced."""
    entry = get_entry(model)
    if entry is not None and entry.cost_per_1k_in is not None:
        return (entry.cost_per_1k_in, entry.cost_per_1k_out or 0.0)

    if model not in _warned:
        _warned.add(model)
        logger.warning(
            "No pricing configured for model '%s'; cost recorded as 0. Add "
            "cost_per_1k_in/out to its catalogue entry.",
            model,
        )
    return (0.0, 0.0)


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a single LLM call.

    Args:
        model: Model name (e.g. "gpt-5.6-luna")
        input_tokens: Number of input/prompt tokens
        output_tokens: Number of output/completion tokens

    Returns:
        Estimated cost in USD, or 0.0 if the model has no configured price.
    """
    price_in, price_out = _lookup_pricing(model)
    cost = (input_tokens / 1000.0) * price_in + (output_tokens / 1000.0) * price_out
    return round(cost, 6)


def estimate_message_cost_usd(model: str, mode: str) -> float:
    """Estimate the real USD cost of one typical message in the given mode
    ("quick" | "mid" | "deep"), for the model-guide page.

    Mode only changes cost for models with supports_reasoning_effort=True
    (see REASONING_OUTPUT_MULTIPLIER) -- for every other model, quick/mid
    cost the same, since reasoning_effort has no effect on them. Deep mode
    additionally triggers a reflection/verification call on every model
    (graph.py), so it always costs roughly double the single-call estimate.
    """
    entry = get_entry(model)
    if entry is None:
        return 0.0

    multiplier = REASONING_OUTPUT_MULTIPLIER[mode] if entry.supports_reasoning_effort else 1.0
    output_tokens = round(TYPICAL_MESSAGE_OUTPUT_TOKENS * multiplier)
    cost = estimate_cost(model, TYPICAL_MESSAGE_INPUT_TOKENS, output_tokens)

    if mode == "deep":
        cost *= 2  # + one reflection/verification call of the same shape

    return cost


def estimate_message_credits(model: str, mode: str, fx_rate: float, with_search: bool = False) -> float:
    """Estimate fractional credits for one typical message.

    This powers a decision aid, not the billing ledger. Real usage is summed
    from actual provider costs over the billing period, so displaying a
    one-credit floor or rounding each illustrative request to a whole credit
    incorrectly makes cheap calls and calls with web search appear identical.
    """
    cost_usd = estimate_message_cost_usd(model, mode)
    if with_search:
        cost_usd += TOOL_COST_USD.get("web_search", 0.0)
    if cost_usd <= 0:
        return 0.0
    return round(usd_cost_to_billed_eur(cost_usd, fx_rate) / CREDIT_VALUE_EUR, 3)
