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
