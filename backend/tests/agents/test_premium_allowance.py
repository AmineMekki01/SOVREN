"""Premium-model classification: which models count as metered/expensive.

The catalogue spans ~75x in price. These tests pin the properties that
derive "premium" from price -- used for the credit system's per-model cost
display. (Deep research no longer has its own cost ceiling/ineligibility
gate on top of this: billing is metered per token now, not per-seat
allowance, so admins can pick any model in their tenant's sovereignty
profile for deep research and it's up to them what they spend.)
"""

from app.domains.agents.runtime.catalogue import (
    CATALOGUE,
    DEFAULT_MODEL,
    get_entry,
    included_cost_per_1m,
    is_premium_model,
    model_tier,
    _blended_cost_per_1m,
)


def test_default_model_is_included_not_premium():
    """Every seat gets the default model unlimited. If it were premium, users
    would be metered on the model they fall back TO, which is circular."""
    assert not is_premium_model(DEFAULT_MODEL)


def test_models_dearer_than_the_included_tier_are_metered():
    """Premium is derived from price, not from the model's name. Hand-set flags
    drifted from the prices they were supposed to reflect twice in one
    session: mistral-large ($0.60/1M) was flagged premium while glm-5.2
    ($2.17/1M) was flagged free, because "Large" sounds expensive and "5.2"
    does not. Deriving it means the flag can never disagree with the price."""
    line = included_cost_per_1m() * 1.25
    for e in CATALOGUE:
        if e.cost_per_1k_in is None:
            continue
        assert is_premium_model(e.id) == (_blended_cost_per_1m(e) > line), e.id


def test_plus_and_pro_tiers_split_at_the_widest_price_gap():
    """Two tiers exist because the metered range alone spans ~10x. The
    boundary sits at the largest jump in the price ladder (44%, between
    claude-sonnet-5 and gpt-5.6-terra) so that a small price change on either
    model is unlikely to cross tiers."""
    assert model_tier("claude-haiku-4-5") == "plus"
    assert model_tier("glm-5.2") == "plus"
    assert model_tier("claude-sonnet-5") == "plus"
    assert model_tier("gpt-5.6-terra") == "pro"
    assert model_tier("claude-opus-4-8") == "pro"
    assert model_tier("claude-fable-5") == "pro"


def test_at_least_one_included_model_per_sovereign_tenant():
    """A sovereign tenant whose allowance runs out must still have something to
    fall back to, or the fallback path has nowhere to go."""
    included = [e for e in CATALOGUE if not is_premium_model(e.id) and e.profile == "eu_sovereign"]
    assert included


def test_default_model_is_affordable_to_give_away():
    """The included model is unlimited, so its cost must be low enough that a
    heavy user cannot threaten the seat price. ~1.25M tokens/user/month."""
    e = get_entry(DEFAULT_MODEL)
    heavy_usd = 1000 * 1.0 * e.cost_per_1k_in + 1000 * 0.25 * e.cost_per_1k_out
    assert heavy_usd < 5.0, f"{DEFAULT_MODEL} costs ${heavy_usd:.2f}/heavy user — too dear to include"
