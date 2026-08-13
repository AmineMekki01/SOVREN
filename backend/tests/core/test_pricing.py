from app.core.pricing import (
    COST_MARKUP,
    CREDIT_VALUE_EUR,
    credits_to_eur,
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
