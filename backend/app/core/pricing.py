"""Model pricing lookup for cost estimation (USD per 1K tokens)."""

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Literal

from app.domains.agents.runtime.catalogue import CATALOGUE, get_entry

logger = logging.getLogger(__name__)

_warned: set[str] = set()

CREDIT_VALUE_EUR = 0.01
MIN_CONTRACT_PRICE_EUR = 150.0
"""Floor for a real, negotiated contract -- below this, a sales-assisted
account likely doesn't clear the cost of landing and supporting it. Zero
stays valid separately (see TenantBillingUpdate validation): it means "no
contract negotiated yet", not "the cheapest possible plan"."""
TOOL_COST_USD = {
    "web_search": 0.005,
}
EMBEDDING_COST_USD_PER_1K = {"qwen3-embedding-8b": 0.0001087}
def pricing_table_version() -> str:
    """Fingerprint the request's database rate snapshot, not import-time constants."""
    return hashlib.sha256(json.dumps({
        "models": sorted((entry.id, entry.litellm_model, entry.cost_per_1k_in, entry.cost_per_1k_out,
                          entry.cost_per_1k_cache_read, entry.cost_per_1k_cache_write, entry.cache_write_rates)
                         for entry in CATALOGUE),
        "tools": TOOL_COST_USD,
        "embedding_models": EMBEDDING_COST_USD_PER_1K,
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
COST_MARKUP = 2.0
"""Tenants are billed 2x real provider cost (~50% gross margin before any
unused-allowance headroom). Applied once, here, in usd_cost_to_billed_eur --
every credit-debit path (enforcement, dashboards) must route through it so
what blocks a conversation matches what a tenant's usage page shows as
"used". Never applied to eur_to_credits, which is the sell side: a
tenant's contract price buys credits at face value, 1 credit = EUR 0.01."""

@dataclass(frozen=True)
class UsagePrice:
    """Provider classification and cost snapshot for a metered call."""

    provider: str
    billing_class: Literal["managed", "customer_hosted", "unpriced"]
    cost_status: Literal["priced", "customer_hosted", "unpriced"]
    cost_source: str
    estimated_cost_usd: float | None
    pricing_version: str
    pricing_snapshot: dict | None = None


_unpriced_usage_warned: set[str] = set()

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


def usage_price(
    model: str, input_tokens: int, output_tokens: int, *,
    cache_read_tokens: int | None = None, cache_write_tokens: int | None = None,
    cache_write_tokens_by_ttl: dict[str, int] | None = None,
) -> UsagePrice:
    """Price inclusive usage once, separating cached input from ordinary input.

    Missing observed cache rates stay unpriced. Unreported cache usage retains
    a base-rate estimate. Reasoning is already included in output tokens.
    """
    if model.startswith("local:"):
        return UsagePrice(
            provider="customer_hosted",
            billing_class="customer_hosted",
            cost_status="customer_hosted",
            cost_source="customer_credentials",
            estimated_cost_usd=0.0,
            pricing_version=pricing_table_version(),
        )
    if model in EMBEDDING_COST_USD_PER_1K:
        return UsagePrice(
            provider="scaleway",
            billing_class="managed",
            cost_status="priced",
            cost_source="scaleway_rate_card",
            estimated_cost_usd=round(input_tokens / 1000 * EMBEDDING_COST_USD_PER_1K[model], 6),
            pricing_version=pricing_table_version(),
        )

    entry = get_entry(model)
    provider = (
        entry.litellm_model.split("/", 1)[0]
        if entry
        else model.split("/", 1)[0] if "/" in model else "unknown"
    )
    read, write = cache_read_tokens or 0, cache_write_tokens or 0
    writes = cache_write_tokens_by_ttl or {"default": write}
    if (read < 0 or write < 0 or read + write > input_tokens
            or any(type(count) is not int or count < 0 for count in writes.values())
            or sum(writes.values()) != write):
        raise ValueError("Cache counters do not reconcile with inclusive input.")
    rates = dict(entry.cache_write_rates) if entry else {}
    snapshot = {
        "currency": "USD", "rate_unit": "per_1k_tokens",
        "model_id": entry.id, "provider_route": entry.litellm_model,
        "input_per_1k": entry.cost_per_1k_in, "output_per_1k": entry.cost_per_1k_out,
        "cache_read_per_1k": entry.cost_per_1k_cache_read,
        "cache_write_per_1k": entry.cost_per_1k_cache_write, "cache_write_rates": rates,
    } if entry else None
    write_rates = {
        ttl: rates.get(ttl, entry.cost_per_1k_cache_write if entry and ttl in {"default", "5m"} else None)
        for ttl in writes
    }
    missing_cache_price = bool(entry) and (
        (read > 0 and entry.cost_per_1k_cache_read is None)
        or any(count > 0 and write_rates[ttl] is None for ttl, count in writes.items())
    )
    if entry is None or entry.cost_per_1k_in is None or entry.cost_per_1k_out is None or missing_cache_price:
        if model not in _unpriced_usage_warned:
            _unpriced_usage_warned.add(model)
            logger.error("Provider usage has incomplete catalogue prices, model=%s", model)
        return UsagePrice(
            provider=provider,
            billing_class="unpriced",
            cost_status="unpriced",
            cost_source="missing_cache_price" if missing_cache_price else "missing_catalogue_price",
            estimated_cost_usd=None,
            pricing_version=pricing_table_version(),
            pricing_snapshot=snapshot,
        )

    cost = ((input_tokens - read - write) * entry.cost_per_1k_in
            + output_tokens * entry.cost_per_1k_out
            + read * (entry.cost_per_1k_cache_read or 0))
    cost += sum(count * write_rates[ttl] for ttl, count in writes.items() if count)
    return UsagePrice(
        provider=provider,
        billing_class="managed",
        cost_status="priced",
        cost_source="model_catalogue" if cache_read_tokens is not None or cache_write_tokens is not None else "model_catalogue_base_estimate",
        estimated_cost_usd=round(cost / 1000, 6),
        pricing_version=pricing_table_version(),
        pricing_snapshot=snapshot,
    )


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
