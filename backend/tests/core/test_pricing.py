from app.core.pricing import (
    COST_MARKUP,
    CREDIT_VALUE_EUR,
    credits_to_eur,
    estimate_message_cost_usd,
    estimate_message_credits,
    eur_to_credits,
    usd_cost_to_billed_eur,
    usd_cost_to_credits,
)


def test_eur_to_credits_and_back_round_trip():
    assert eur_to_credits(1.00) == round(1.00 / CREDIT_VALUE_EUR)
    assert credits_to_eur(eur_to_credits(5.00)) == round(eur_to_credits(5.00) * CREDIT_VALUE_EUR, 6)


def test_credit_value_is_a_small_positive_fraction_of_a_euro():
    assert 0 < CREDIT_VALUE_EUR < 1


def test_cost_markup_is_greater_than_one():
    # Tenants are billed more credits than raw provider cost implies -- this
    # is what actually guarantees gross margin, independent of how much of a
    # tenant's monthly allowance goes unused.
    assert COST_MARKUP > 1.0


def test_usd_cost_to_billed_eur_applies_fx_then_markup():
    assert usd_cost_to_billed_eur(1.00, fx_rate=0.92) == 0.92 * COST_MARKUP


def test_usd_cost_to_credits_converts_through_the_fx_rate_and_markup():
    # $1.00 at fx=0.92 -> EUR0.92 -> marked up by COST_MARKUP -> credits.
    # NOT 92 credits, which would mean billing tenants at cost with zero
    # margin on the compute itself.
    assert usd_cost_to_credits(1.00, fx_rate=0.92) == round(0.92 * COST_MARKUP / CREDIT_VALUE_EUR)


def test_usd_cost_to_credits_matches_eur_to_credits_of_the_billed_amount():
    assert usd_cost_to_credits(3.50, fx_rate=0.9) == eur_to_credits(usd_cost_to_billed_eur(3.50, 0.9))


def test_estimate_message_cost_is_flat_across_modes_for_non_reasoning_models():
    # mistral-large-2512 doesn't support_reasoning_effort -- quick and mid
    # must cost identically, since mode has zero effect on it.
    quick = estimate_message_cost_usd("mistral-large-2512", "quick")
    mid = estimate_message_cost_usd("mistral-large-2512", "mid")
    assert quick == mid > 0


def test_estimate_message_cost_deep_mode_roughly_doubles_the_non_reasoning_baseline():
    # Deep mode always adds a reflection/verification call, even on models
    # with no reasoning-effort mechanism.
    quick = estimate_message_cost_usd("mistral-large-2512", "quick")
    deep = estimate_message_cost_usd("mistral-large-2512", "deep")
    assert deep == quick * 2


def test_estimate_message_cost_scales_with_reasoning_effort_for_supporting_models():
    # gpt-5.6-luna supports_reasoning_effort=True -- deep must cost
    # meaningfully more than quick, from the reasoning-effort multiplier
    # alone (before doubling for the reflection call).
    quick = estimate_message_cost_usd("gpt-5.6-luna", "quick")
    mid = estimate_message_cost_usd("gpt-5.6-luna", "mid")
    deep = estimate_message_cost_usd("gpt-5.6-luna", "deep")
    assert quick < mid < deep


def test_estimate_message_credits_with_search_costs_more_than_without():
    # glm-5.2, not mistral-large-2512 -- mistral-large is cheap enough that
    # both variants floor to the same 1 credit, which would make this test
    # meaningless. See test_estimate_message_credits_floors_at_one_credit.
    without = estimate_message_credits("glm-5.2", "quick", fx_rate=0.92, with_search=False)
    with_search = estimate_message_credits("glm-5.2", "quick", fx_rate=0.92, with_search=True)
    assert with_search > without


def test_estimate_message_credits_unknown_model_is_zero():
    assert estimate_message_credits("not-a-real-model", "quick", fx_rate=0.92) == 0


def test_estimate_message_credits_floors_at_one_credit_for_very_cheap_models():
    # mistral-large-2512's real per-message cost is small enough to round to
    # 0 credits, which would read as "free" rather than "very cheap".
    raw_cost = estimate_message_cost_usd("mistral-large-2512", "quick")
    assert usd_cost_to_credits(raw_cost, fx_rate=0.92) == 0  # the unfloored reality
    assert estimate_message_credits("mistral-large-2512", "quick", fx_rate=0.92) == 1
