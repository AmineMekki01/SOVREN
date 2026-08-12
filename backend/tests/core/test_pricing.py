from app.core.pricing import CREDIT_VALUE_EUR, credits_to_eur, eur_to_credits, usd_cost_to_credits


def test_eur_to_credits_and_back_round_trip():
    assert eur_to_credits(1.00) == round(1.00 / CREDIT_VALUE_EUR)
    assert credits_to_eur(eur_to_credits(5.00)) == round(eur_to_credits(5.00) * CREDIT_VALUE_EUR, 6)


def test_credit_value_is_a_small_positive_fraction_of_a_euro():
    assert 0 < CREDIT_VALUE_EUR < 1


def test_usd_cost_to_credits_converts_through_the_fx_rate_first():
    # $1.00 at fx=0.92 -> EUR0.92 -> 92 credits, NOT 100 (which would be
    # treating the USD amount as if it were already EUR).
    assert usd_cost_to_credits(1.00, fx_rate=0.92) == 92


def test_usd_cost_to_credits_matches_eur_to_credits_of_the_converted_amount():
    assert usd_cost_to_credits(3.50, fx_rate=0.9) == eur_to_credits(3.50 * 0.9)
