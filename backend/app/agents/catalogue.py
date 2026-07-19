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
    is_premium: bool = False



CATALOGUE: tuple[ModelEntry, ...] = (
    # -- Frontier: US providers, EU data residency + zero retention (L2) --
    ModelEntry("gpt-5.6-sol", "openai/gpt-5.6-sol", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Sol", "openai_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.030, is_premium=True),
    ModelEntry("gpt-5.6-terra", "openai/gpt-5.6-terra", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Terra", "openai_api_key",
               cost_per_1k_in=0.0025, cost_per_1k_out=0.015, is_premium=True),
    ModelEntry("gpt-5.6-luna", "openai/gpt-5.6-luna", FRONTIER, _L2,
               1_050_000, "GPT-5.6 Luna", "openai_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.006, is_premium=True),
    ModelEntry("claude-fable-5", "anthropic/claude-fable-5", FRONTIER, _L2,
               1_000_000, "Claude Fable 5", "anthropic_api_key",
               cost_per_1k_in=0.010, cost_per_1k_out=0.050, is_premium=True),
    ModelEntry("claude-opus-4-8", "anthropic/claude-opus-4-8", FRONTIER, _L2,
               200_000, "Claude Opus 4.8", "anthropic_api_key",
               cost_per_1k_in=0.005, cost_per_1k_out=0.025, is_premium=True),
    ModelEntry("claude-sonnet-5", "anthropic/claude-sonnet-5", FRONTIER, _L2,
               1_000_000, "Claude Sonnet 5", "anthropic_api_key",
               cost_per_1k_in=0.002, cost_per_1k_out=0.010, is_premium=True),
    ModelEntry("claude-haiku-4-5", "anthropic/claude-haiku-4-5", FRONTIER, _L2,
               200_000, "Claude Haiku 4.5", "anthropic_api_key",
               cost_per_1k_in=0.001, cost_per_1k_out=0.005, is_premium=True),

    # -- EU Sovereign via Scaleway, France (L3). Every id verified against
    ModelEntry("glm-5.2", "scaleway/glm-5.2", EU_SOVEREIGN, _L3,
               262_144, "GLM-5.2 (Scaleway)", "scw_secret_key",
               cost_per_1k_in=0.0018, cost_per_1k_out=0.0055,
               emits_reasoning=True),


    # -- EU Sovereign via Mistral's own API (L3). Needs MISTRAL_API_KEY, which
    ModelEntry("mistral-large-2512", "mistral/mistral-large-2512",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Large", "mistral_api_key", 
               cost_per_1k_in=0.0005, cost_per_1k_out=0.0015, is_premium=True),
    ModelEntry("mistral-medium-3-5", "mistral/mistral-medium-3-5",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Medium 3.5", "mistral_api_key", 
               cost_per_1k_in=0.0015, cost_per_1k_out=0.0075),             
    ModelEntry("mistral-small-2603", "mistral/mistral-small-2603",
               EU_SOVEREIGN, _L3, 262_144, "Mistral Small 2603", "mistral_api_key", 
               cost_per_1k_in=0.00015, cost_per_1k_out=0.0006),

)



DEFAULT_MODEL = "mistral-large-2512"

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


def is_premium_model(model_id: str) -> bool:
    """Whether using this model draws down the tenant's per-seat allowance."""
    entry = get_entry(model_id)
    return bool(entry and entry.is_premium)



DEEP_RESEARCH_MAX_MODEL = "glm-5.2"
DEEP_RESEARCH_DEFAULT_MODEL = "glm-5.2"


def _blended_cost_per_1m(entry: ModelEntry) -> float:
    """Cost of 1M tokens at a typical 80% input / 20% output mix."""
    return 800 * (entry.cost_per_1k_in or 0.0) + 200 * (entry.cost_per_1k_out or 0.0)


def deep_research_cost_ceiling() -> float:
    anchor = get_entry(DEEP_RESEARCH_MAX_MODEL)
    return _blended_cost_per_1m(anchor) if anchor else 0.0


def is_allowed_for_deep_research(model_id: str) -> bool:
    """Whether research may use this model, by cost rather than by name."""
    entry = get_entry(model_id)
    if entry is None:
        return False
    return _blended_cost_per_1m(entry) <= deep_research_cost_ceiling() + 1e-9


def models_for_deep_research(profile: str) -> tuple[ModelEntry, ...]:
    """Research-eligible models within a sovereignty profile."""
    return tuple(
        e for e in models_for_profile(profile) if is_allowed_for_deep_research(e.id)
    )
