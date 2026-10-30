"""The model catalogue: what can run, and under whose law."""

from collections.abc import Mapping, Sequence
from contextvars import ContextVar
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
    status: str = "active"
    supports_tools: bool = True
    supports_images: bool = False
    default_reasoning_effort: str = "none"
    reasoning_efforts: tuple[str, ...] = ()
    cost_per_1k_cache_read: float | None = None
    cost_per_1k_cache_write: float | None = None
    cache_write_rates: tuple[tuple[str, float], ...] = ()



DEFAULT_MODEL = "platform:default"


@dataclass(frozen=True)
class CatalogueSnapshot:
    """Database model metadata pinned to an execution context."""
    entries: tuple[ModelEntry, ...]
    default_model_id: str
    generation: int

    def lookup(self, model_id: str) -> ModelEntry | None:
        """Fold internal IDs, but preserve case-sensitive provider routing identities."""
        key = self.default_model_id if model_id == DEFAULT_MODEL else model_id
        return (next((entry for entry in self.entries if entry.id.lower() == key.lower()), None)
                or next((entry for entry in self.entries if entry.litellm_model == key), None))


_snapshot: ContextVar[CatalogueSnapshot | None] = ContextVar("model_catalogue_snapshot", default=None)
_last_loaded: CatalogueSnapshot | None = None


def current_snapshot() -> CatalogueSnapshot:
    """Require initialized database state; never fall back to packaged model definitions."""
    value = _snapshot.get() or _last_loaded
    if value is None:
        raise RuntimeError("Model catalogue is not initialized. Apply the catalogue database upgrade.")
    return value


class _CatalogueView(Sequence):
    """Compatibility view for synchronous consumers, backed by database snapshots."""
    def __iter__(self):
        return iter(tuple(e for e in current_snapshot().entries if e.status in {"active", "deprecated"}))

    def __len__(self):
        return sum(1 for _ in self)

    def __getitem__(self, index):
        return tuple(self)[index]


CATALOGUE = _CatalogueView()


def get_entry(model_id: str) -> ModelEntry | None:
    """Exact lookup, case-insensitive.

    Never substring, that was the gpt-5.4-mini bug in context.py. Case is
    folded because providers disagree on it (Scaleway serves 'glm-5.2'
    lowercase) and a wrong-case id would otherwise 404 at call time; the
    canonical `entry.litellm_model` is what actually gets sent.
    Pending/retired metadata remains readable for diagnostics and accounting.
    A lookup alone does not authorize inference.
    """
    return current_snapshot().lookup(model_id)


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


def is_model_allowed(model_id: str, profile: str, include_sovereign: bool = False) -> bool:
    """Whether `model_id` belongs to `profile` -- see validate_model_allowed
    for the raising counterpart and the meaning of `include_sovereign`."""
    entry = get_entry(model_id)
    profiles = {FRONTIER, EU_SOVEREIGN} if profile == FRONTIER and include_sovereign else {profile}
    return bool(entry and entry.status in {"active", "deprecated"} and entry.profile in profiles)


def validate_model_allowed(model_id: str, profile: str, include_sovereign: bool = False, *, allow_deprecated=False) -> None:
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
    if not is_model_allowed(model_id, profile, include_sovereign):
        raise SovereigntyViolation(
            f"model '{model_id}' is not permitted under sovereignty profile '{profile}'"
        )
    if not allow_deprecated and get_entry(model_id).status == "deprecated":
        raise SovereigntyViolation(f"Model '{model_id}' is deprecated. Choose an active model for a new selection.")


def models_for_profile(
    profile: str, only_available: bool = False, include_sovereign: bool = False,
    *, include_deprecated: bool = False,
) -> tuple[ModelEntry, ...]:
    """Models belonging to a sovereignty profile.

    `only_available` drops models whose API key is not configured, so an admin
    is never shown a choice that would 500 on first use.
    Deprecated entries are omitted unless explicitly requested for existing selections.

    `include_sovereign` unions in EU_SOVEREIGN entries, but only when `profile`
    is FRONTIER -- a tenant who has already accepted US jurisdiction exposure
    gains nothing but options by also seeing sovereign models. It is a no-op
    for the EU_SOVEREIGN profile: that tenant's guarantee never widens to
    include frontier models, so this parameter is deliberately ignored there.
    """
    profiles = (FRONTIER, EU_SOVEREIGN) if profile == FRONTIER and include_sovereign else (profile,)
    statuses = {"active", "deprecated"} if include_deprecated else {"active"}
    entries = tuple(e for e in CATALOGUE if e.profile in profiles and e.status in statuses)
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


class _ContextWindows(Mapping):
    def __iter__(self):
        return iter(e.id for e in CATALOGUE)

    def __len__(self):
        return len(CATALOGUE)

    def __getitem__(self, key):
        entry = get_entry(key)
        if entry is None:
            raise KeyError(key)
        return entry.context_window


MODEL_CONTEXT_WINDOWS = _ContextWindows()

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
