"""The model catalogue: what can run, and under whose law."""

from dataclasses import dataclass
from typing import Literal

SovereigntyProfile = Literal["frontier_eu_resident", "eu_sovereign"]

FRONTIER: SovereigntyProfile = "frontier_eu_resident"
EU_SOVEREIGN: SovereigntyProfile = "eu_sovereign"

_L2 = "EU data residency, US jurisdiction"
_L3 = "EU jurisdiction, CLOUD Act immune"

@dataclass(frozen=True)
class ModelEntry:
    id: str
    litellm_model: str
    profile: SovereigntyProfile
    jurisdiction: str
    context_window: int
    label: str
    api_key_setting: str
    cost_per_1k_in: float | None = None
    cost_per_1k_out: float | None = None
    emits_reasoning: bool = False
    open_weight: bool = False
    supports_reasoning_effort: bool = False
    max_output_tokens: int | None = None



CATALOGUE: tuple[ModelEntry, ...] = (
    # -- Frontier: US providers, EU data residency + zero retention (L2) --
    ModelEntry(id="gpt-5.6-sol", litellm_model="openai/gpt-5.6-sol",
               profile=FRONTIER, jurisdiction=_L2, context_window=1_050_000,
               label="GPT-5.6 Sol", api_key_setting="openai_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.030,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="gpt-5.6-terra", litellm_model="openai/gpt-5.6-terra",
               profile=FRONTIER, jurisdiction=_L2, context_window=1_050_000,
               label="GPT-5.6 Terra", api_key_setting="openai_api_key",
               cost_per_1k_in=0.0025, cost_per_1k_out=0.015,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="gpt-5.6-luna", litellm_model="openai/gpt-5.6-luna",
               profile=FRONTIER, jurisdiction=_L2, context_window=1_050_000,
               label="GPT-5.6 Luna", api_key_setting="openai_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.006,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="claude-fable-5", litellm_model="anthropic/claude-fable-5",
               profile=FRONTIER, jurisdiction=_L2, context_window=1_000_000,
               label="Claude Fable 5", api_key_setting="anthropic_api_key",
               cost_per_1k_in=0.010, cost_per_1k_out=0.050,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="claude-opus-4-8", litellm_model="anthropic/claude-opus-4-8",
               profile=FRONTIER, jurisdiction=_L2, context_window=200_000,
               label="Claude Opus 4.8", api_key_setting="anthropic_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.025,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="claude-sonnet-5", litellm_model="anthropic/claude-sonnet-5",
               profile=FRONTIER, jurisdiction=_L2, context_window=1_000_000,
               label="Claude Sonnet 5", api_key_setting="anthropic_api_key",
               cost_per_1k_in=0.002, cost_per_1k_out=0.010,
               supports_reasoning_effort=True, max_output_tokens=128_000),
    ModelEntry(id="claude-haiku-4-5", litellm_model="anthropic/claude-haiku-4-5",
               profile=FRONTIER, jurisdiction=_L2, context_window=200_000,
               label="Claude Haiku 4.5", api_key_setting="anthropic_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.005,
               supports_reasoning_effort=True, max_output_tokens=64_000),

    # -- EU Sovereign via Scaleway, France (L3) --
    ModelEntry(id="glm-5.2", litellm_model="scaleway/glm-5.2",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=262_144,
               label="GLM-5.2 (Scaleway)", api_key_setting="scw_secret_key",
               cost_per_1k_in=0.0018, cost_per_1k_out=0.0055,
               emits_reasoning=True, open_weight=True, max_output_tokens=16_000),

    ModelEntry(id="deepseek-v4-flash-0731", litellm_model="scaleway/deepseek-v4-flash-0731",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=262_144,
               label="DeepSeek v4 Flash (Scaleway)", api_key_setting="scw_secret_key",
               cost_per_1k_in=0.00004, cost_per_1k_out=0.00008,
               emits_reasoning=True, open_weight=True, max_output_tokens=32_000),

    # -- EU Sovereign via Mistral's own API (L3). GLM-5.2 hosted here comes in
    ModelEntry(id="glm-5.2-mistral", litellm_model="mistral/zai-glm-5-2",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=1_000_000,
               label="GLM-5.2 (Mistral)", api_key_setting="mistral_api_key",
               cost_per_1k_in=0.00119, cost_per_1k_out=0.00374,
               emits_reasoning=True, open_weight=True, max_output_tokens=128_000),
    ModelEntry(id="mistral-large-2512", litellm_model="mistral/mistral-large-2512",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=262_144,
               label="Mistral Large", api_key_setting="mistral_api_key",
               cost_per_1k_in=0.0005, cost_per_1k_out=0.0015, max_output_tokens=262_144),
    ModelEntry(id="mistral-medium-3-5", litellm_model="mistral/mistral-medium-3-5",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=262_144,
               label="Mistral Medium 3.5", api_key_setting="mistral_api_key",
               cost_per_1k_in=0.0015, cost_per_1k_out=0.0075, max_output_tokens=262_144),
    ModelEntry(id="mistral-small-2603", litellm_model="mistral/mistral-small-2603",
               profile=EU_SOVEREIGN, jurisdiction=_L3, context_window=262_144,
               label="Mistral Small 2603", api_key_setting="mistral_api_key",
               cost_per_1k_in=0.00015, cost_per_1k_out=0.0006, max_output_tokens=262_144),
)


DEFAULT_MODEL = "mistral-large-2512"

_BY_ID: dict[str, ModelEntry] = {e.id.lower(): e for e in CATALOGUE}


def get_entry(model_id: str) -> ModelEntry | None:
    """Exact lookup, case-insensitive.

    Never substring, that was the gpt-5.4-mini bug in context.py. Case is
    folded because providers disagree on it (Scaleway serves 'glm-5.2'
    lowercase) and a wrong-case id would otherwise 404 at call time; the
    canonical `entry.litellm_model` is what actually gets sent.
    """
    return _BY_ID.get(model_id.lower())


def effective_max_output_tokens(entry: ModelEntry) -> int:
    """`entry.max_output_tokens` where published, else the context window as
    the best available upper bound."""
    return entry.max_output_tokens or entry.context_window


def is_available(entry: ModelEntry) -> bool:
    """Whether this deployment has the credential the model needs.

    Imported lazily so the catalogue stays a pure data module and can be
    imported by tests without pulling in settings.
    """
    from app.core.config import settings

    return bool(getattr(settings, entry.api_key_setting, ""))


class SovereigntyViolation(Exception):
    """Raised when a model id is not permitted under a sovereignty profile."""


def validate_model_allowed(model_id: str, profile: str, include_sovereign: bool = False) -> None:
    """Raise SovereigntyViolation unless `model_id` belongs to `profile`.

    Unlike the models-list endpoint (a UI affordance that only ever *offers*
    compliant choices), this is the actual guard: call it wherever a model id
    gets persisted into an agent's config, so a stale profile change or an
    API caller bypassing the UI can't put a non-compliant model into a live
    config. An unknown id fails closed rather than silently passing.

    `include_sovereign` widens a frontier tenant's allowed set to also cover
    EU_SOVEREIGN models when they've opted in; it has no effect for the
    eu_sovereign profile itself, which never gains frontier access.
    """
    allowed = {e.id for e in models_for_profile(profile, include_sovereign=include_sovereign)}
    if model_id not in allowed:
        raise SovereigntyViolation(
            f"model '{model_id}' is not permitted under sovereignty profile '{profile}'"
        )


def models_for_profile(
    profile: str, only_available: bool = False, include_sovereign: bool = False,
) -> tuple[ModelEntry, ...]:
    """Models belonging to a sovereignty profile.

    `only_available` drops models whose API key is not configured, so an admin
    is never shown a choice that would 500 on first use.

    `include_sovereign` unions in EU_SOVEREIGN entries, but only when `profile`
    is FRONTIER -- a tenant who has already accepted US jurisdiction exposure
    gains nothing but options by also seeing sovereign models. It is a no-op
    for the EU_SOVEREIGN profile: that tenant's guarantee never widens to
    include frontier models, so this parameter is deliberately ignored there.
    """
    profiles = (FRONTIER, EU_SOVEREIGN) if profile == FRONTIER and include_sovereign else (profile,)
    entries = tuple(e for e in CATALOGUE if e.profile in profiles)
    if only_available:
        entries = tuple(e for e in entries if is_available(e))
    return entries


def cheapest_model_id(profile: str = EU_SOVEREIGN) -> str:
    """Lowest blended-cost, credential-available model in a sovereignty
    profile. For cheap utility calls (e.g. query rewriting) that don't need
    the calling agent's own configured model. Falls back to DEFAULT_MODEL if
    nothing in the profile is currently usable."""
    entries = models_for_profile(profile, only_available=True)
    if not entries:
        return DEFAULT_MODEL
    return min(entries, key=_blended_cost_per_1m).id


MODEL_CONTEXT_WINDOWS: dict[str, int] = {e.id: e.context_window for e in CATALOGUE}

PLUS_COST_MULTIPLIER = 1.25
PRO_COST_MULTIPLIER = 7.0

ModelTier = Literal["included", "plus", "pro"]


def _blended_cost_per_1m(entry: ModelEntry) -> float:
    """A model's two prices collapsed into one comparable figure.

    Weighted by `settings.token_mix_input_ratio` rather than a flat average,
    because output costs 3-5x input, at a low input share an output-heavy
    model looks far more expensive than a naive average suggests, and the
    ranking changes with it. The ratio is a deliberately conservative
    assumption (see config.py), not a measurement.
    """
    from app.core.config import settings

    r = settings.token_mix_input_ratio
    return 1000 * r * (entry.cost_per_1k_in or 0.0) + 1000 * (1 - r) * (
        entry.cost_per_1k_out or 0.0
    )


def included_cost_per_1m() -> float:
    """Cost of the model every seat gets unlimited. Both tier lines are drawn
    from this, so raising the default automatically widens what is included."""
    entry = get_entry(DEFAULT_MODEL)
    return _blended_cost_per_1m(entry) if entry else 0.0


def model_tier(model_id: str) -> ModelTier:
    """Which allowance, if any, using this model draws down.

    An unknown model id returns "included" (fails open, never metered) rather
    than guessing -- there is no price to compare, so treating it as
    restricted would be an arbitrary decision, not a derived one.
    """
    entry = get_entry(model_id)
    if entry is None or entry.cost_per_1k_in is None:
        return "included"

    cost = _blended_cost_per_1m(entry)
    line = included_cost_per_1m()
    if cost <= line * PLUS_COST_MULTIPLIER:
        return "included"
    if cost <= line * PRO_COST_MULTIPLIER:
        return "plus"
    return "pro"


def is_premium_model(model_id: str) -> bool:
    """Whether using this model draws down a tenant's per-seat allowance, of
    either tier. Kept as the one place callers ask "is this metered at all",
    so most of the codebase does not need to know there are two tiers."""
    return model_tier(model_id) != "included"


def is_allowed_for_deep_research(model_id: str) -> bool:
    """Research may use any included model, and no metered one -- of either
    tier. Deliberately not "included or plus": a research run is ~124 LLM
    calls, so even a Plus-tier model (up to 7x the included cost) could burn
    a meaningful fraction of that allowance in a single run, whereas the
    included tier costs cents regardless of run count.
    """
    return get_entry(model_id) is not None and model_tier(model_id) == "included"


def models_for_deep_research(profile: str, include_sovereign: bool = False) -> tuple[ModelEntry, ...]:
    """Research-eligible models within a sovereignty profile."""
    return tuple(
        e for e in models_for_profile(profile, include_sovereign=include_sovereign)
        if is_allowed_for_deep_research(e.id)
    )
