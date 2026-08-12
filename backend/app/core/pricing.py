"""Model pricing lookup for cost estimation (USD per 1K tokens)."""

import logging

from app.domains.agents.catalogue import get_entry

logger = logging.getLogger(__name__)

_warned: set[str] = set()

CREDIT_VALUE_EUR = 0.01
"""One Sovren credit = EUR 0.01. Platform-wide, fixed -- not negotiated per
tenant (see docs/superpowers/specs/2026-08-12-token-credit-system-design.md).
All tenant-facing pricing (credits, contract price) is EUR-denominated. Real
provider cost stays tracked in USD (`TokenUsage.estimated_cost_usd`) since
that's the currency our invoices actually come in -- converting USD spend
into credits goes through the prevailing USD->EUR rate first via
`usd_cost_to_credits`, rather than treating a USD cost as if it were EUR."""


def eur_to_credits(eur: float) -> int:
    """Convert a EUR amount into whole Sovren credits, rounded to the nearest credit."""
    return round(eur / CREDIT_VALUE_EUR)


def credits_to_eur(credits: int) -> float:
    """Convert a whole-credit amount into its EUR value."""
    return round(credits * CREDIT_VALUE_EUR, 6)


def usd_cost_to_credits(usd: float, fx_rate: float) -> int:
    """Convert a USD cost (as tracked on TokenUsage.estimated_cost_usd) into
    Sovren credits, via the prevailing USD->EUR rate (`settings.usd_to_eur_rate`)."""
    return eur_to_credits(usd * fx_rate)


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
