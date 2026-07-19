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



CATALOGUE: tuple[ModelEntry, ...] = (
    # -- Frontier: US providers, EU data residency + zero retention (L2) --
    ModelEntry("gpt-5.6-sol", "openai/gpt-5.6-sol", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Sol", "openai_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.030),
    ModelEntry("gpt-5.6-terra", "openai/gpt-5.6-terra", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Terra", "openai_api_key",
               cost_per_1k_in=0.0025, cost_per_1k_out=0.015),
    ModelEntry("gpt-5.6-luna", "openai/gpt-5.6-luna", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Luna", "openai_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.006),
    ModelEntry("claude-fable-5", "anthropic/claude-fable-5", FRONTIER, _L2,
               1_000_000, "Claude Fable 5", "anthropic_api_key",
               cost_per_1k_in=0.010, cost_per_1k_out=0.050),
    ModelEntry("claude-opus-4-8", "anthropic/claude-opus-4-8", FRONTIER, _L2,
               200_000, "Claude Opus 4.8", "anthropic_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.025),
    ModelEntry("claude-sonnet-5", "anthropic/claude-sonnet-5", FRONTIER, _L2,
               1_000_000, "Claude Sonnet 5", "anthropic_api_key",
               cost_per_1k_in=0.002, cost_per_1k_out=0.010),
    ModelEntry("claude-haiku-4-5", "anthropic/claude-haiku-4-5", FRONTIER, _L2,
               200_000, "Claude Haiku 4.5", "anthropic_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.005),

    # -- EU Sovereign via Scaleway, France (L3). Every id verified against
    ModelEntry("glm-5.2", "scaleway/glm-5.2", EU_SOVEREIGN, _L3,
               262_144, "GLM-5.2 (Scaleway)", "scw_secret_key",
               cost_per_1k_in=0.0018, cost_per_1k_out=0.0055,
               emits_reasoning=True),


    # -- EU Sovereign via Mistral's own API (L3). Needs MISTRAL_API_KEY, which
    ModelEntry("mistral-large-2512", "mistral/mistral-large-2512",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Large", "mistral_api_key", 
               cost_per_1k_in=0.0005, cost_per_1k_out=0.0015),
    ModelEntry("mistral-medium-3-5", "mistral/mistral-medium-3-5",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Medium 3.5", "mistral_api_key", 
               cost_per_1k_in=0.0015, cost_per_1k_out=0.0075),             
    ModelEntry("mistral-small-2603", "mistral/mistral-small-2603",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Small 2603", "mistral_api_key", 
               cost_per_1k_in=0.00015, cost_per_1k_out=0.0006),

)



DEFAULT_MODEL = "mistral-medium-3-5"

_BY_ID: dict[str, ModelEntry] = {e.id.lower(): e for e in CATALOGUE}


def get_entry(model_id: str) -> ModelEntry | None:
    """Exact lookup, case-insensitive.

    Never substring -- that was the gpt-5.4-mini bug in context.py. Case is
    folded because providers disagree on it (Scaleway serves 'glm-5.2'
    lowercase) and a wrong-case id would otherwise 404 at call time; the
    canonical `entry.litellm_model` is what actually gets sent.
    """
    return _BY_ID.get(model_id.lower())


def is_available(entry: ModelEntry) -> bool:
    """Whether this deployment has the credential the model needs.

    Imported lazily so the catalogue stays a pure data module and can be
    imported by tests without pulling in settings.
    """
    from app.core.config import settings

    return bool(getattr(settings, entry.api_key_setting, ""))


def models_for_profile(profile: str, only_available: bool = False) -> tuple[ModelEntry, ...]:
    """Models belonging to a sovereignty profile.

    `only_available` drops models whose API key is not configured, so an admin
    is never shown a choice that would 500 on first use.
    """
    entries = tuple(e for e in CATALOGUE if e.profile == profile)
    if only_available:
        entries = tuple(e for e in entries if is_available(e))
    return entries


MODEL_CONTEXT_WINDOWS: dict[str, int] = {e.id: e.context_window for e in CATALOGUE}


# A model costs more than the one we include for free -> it is metered against
# the tenant's per-seat allowance. Derived rather than hand-flagged: the flags
# were set from model NAMES and drifted from the prices, so mistral-large ($0.60)
# was metered while glm-5.2 ($2.17) was unlimited.
#
# The band matters. A model 3% dearer than the default is not commercially
# different, and a knife-edge boundary would reclassify models on a rounding
# change. 1.25x is wide enough that crossing it is a real difference.
PREMIUM_COST_MULTIPLIER = 1.25


def _blended_cost_per_1m(entry: ModelEntry) -> float:
    """A model's two prices collapsed into one comparable figure.

    Weighted by the real input/output mix rather than a flat average, because
    output costs 3-5x input: at a 90/10 mix an output-heavy model looks far
    cheaper than a naive average suggests, and the ranking changes with it.
    """
    from app.core.config import settings

    r = settings.token_mix_input_ratio
    return 1000 * r * (entry.cost_per_1k_in or 0.0) + 1000 * (1 - r) * (
        entry.cost_per_1k_out or 0.0
    )


def included_cost_per_1m() -> float:
    """Cost of the model every seat gets unlimited. The premium line is drawn
    from this, so raising the default automatically widens what is included."""
    entry = get_entry(DEFAULT_MODEL)
    return _blended_cost_per_1m(entry) if entry else 0.0


def is_premium_model(model_id: str) -> bool:
    """Whether using this model draws down the tenant's per-seat allowance."""
    entry = get_entry(model_id)
    if entry is None or entry.cost_per_1k_in is None:
        return False
    return _blended_cost_per_1m(entry) > included_cost_per_1m() * PREMIUM_COST_MULTIPLIER


def is_allowed_for_deep_research(model_id: str) -> bool:
    """Research may use any included model, and no metered one.

    Deliberately the same line as `is_premium_model` rather than a second
    threshold. A separate ceiling was two numbers that had to stay consistent --
    exactly the drift this module keeps suffering from. The economics agree:
    a run is ~124 calls, and at the most expensive included model that is well
    under one seat's monthly allowance.
    """
    return get_entry(model_id) is not None and not is_premium_model(model_id)


def models_for_deep_research(profile: str) -> tuple[ModelEntry, ...]:
    """Research-eligible models within a sovereignty profile."""
    return tuple(
        e for e in models_for_profile(profile) if is_allowed_for_deep_research(e.id)
    )
