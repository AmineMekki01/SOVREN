"""Premium-model allowance: the mechanism that caps COGS per seat.

The catalogue spans ~75x in price, so an unmetered seat is an unbounded
liability. These tests pin the properties that make a flat seat price safe.
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.domains.agents.catalogue import (
    CATALOGUE,
    DEFAULT_MODEL,
    get_entry,
    included_cost_per_1m,
    is_allowed_for_deep_research,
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


def test_research_eligibility_tracks_premium_exactly():
    """One line, not two. A separate research ceiling anchored to its own model
    means two thresholds that must be kept consistent -- exactly the drift
    that made the premium flags wrong in the first place."""
    for e in CATALOGUE:
        assert is_allowed_for_deep_research(e.id) is (not is_premium_model(e.id)), e.id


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


def test_the_included_default_is_never_metered():
    """Circular otherwise: the model users fall back TO cannot itself require
    allowance the user has just run out of."""
    assert not is_premium_model(DEFAULT_MODEL)
    assert is_allowed_for_deep_research(DEFAULT_MODEL)


def test_genuinely_expensive_models_are_barred_from_research():
    for mid in ("claude-fable-5", "claude-opus-4-8", "gpt-5.6-sol", "gpt-5.6-terra"):
        assert not is_allowed_for_deep_research(mid), f"{mid} is too dear for research"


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


@pytest.mark.asyncio
async def test_zero_allowance_means_unlimited_not_blocked(session_factory, monkeypatch):
    """0 must not silently switch off a tier for a tenant that simply has no
    entitlement configured for it -- that would break existing customers."""
    from app.models import Tenant
    from app.domains.usage.services import token_tracker

    tid = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(
            id=tid, slug="zero-allow", name="Zero",
            plus_allowance_eur_per_seat=0.0, pro_allowance_eur_per_seat=0.0,
        ))
        await session.commit()

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uuid.uuid4(), tid)
    assert status.plus.exhausted is False
    assert status.pro.exhausted is False


@pytest.mark.asyncio
async def test_unknown_tenant_fails_open(session_factory, monkeypatch):
    """Accounting must never break a chat turn."""
    from app.domains.usage.services import token_tracker

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uuid.uuid4(), uuid.uuid4())
    assert status.plus.exhausted is False
    assert status.pro.exhausted is False


@pytest.mark.asyncio
async def test_plus_spend_exhausts_plus_allowance(session_factory, monkeypatch):
    from app.models import Tenant, TokenUsage
    from app.domains.usage.services import token_tracker

    tid, uid = uuid.uuid4(), uuid.uuid4()
    plus_model = next(e for e in CATALOGUE if model_tier(e.id) == "plus")

    async with session_factory() as session:
        session.add(Tenant(
            id=tid, slug="plus-spender", name="Plus Spender",
            plus_allowance_eur_per_seat=6.0, pro_allowance_eur_per_seat=3.0,
        ))
        session.add(TokenUsage(
            tenant_id=tid, user_id=uid, agent_slug="hr", model=plus_model.id,
            input_tokens=0, output_tokens=0, total_tokens=0,
            estimated_cost_usd=10.0, created_at=datetime.now(UTC),
        ))
        await session.commit()

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uid, tid)
    assert status.plus.exhausted is True
    assert status.plus.used_eur > 6.0
    assert status.plus.allowance_eur == 6.0


@pytest.mark.asyncio
async def test_the_two_tiers_are_independent_budgets(session_factory, monkeypatch):
    """The whole point of splitting the allowance: exhausting Plus must not
    touch Pro, and vice versa. A shared pool would put us back to one number
    that cannot fit both the moderate and the genuinely expensive models."""
    from app.models import Tenant, TokenUsage
    from app.domains.usage.services import token_tracker

    tid, uid = uuid.uuid4(), uuid.uuid4()
    plus_model = next(e for e in CATALOGUE if model_tier(e.id) == "plus")

    async with session_factory() as session:
        session.add(Tenant(
            id=tid, slug="plus-only-spender", name="Plus Only",
            plus_allowance_eur_per_seat=6.0, pro_allowance_eur_per_seat=3.0,
        ))
        session.add(TokenUsage(
            tenant_id=tid, user_id=uid, agent_slug="hr", model=plus_model.id,
            input_tokens=0, output_tokens=0, total_tokens=0,
            estimated_cost_usd=10.0, created_at=datetime.now(UTC),
        ))
        await session.commit()

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uid, tid)
    assert status.plus.exhausted is True
    assert status.pro.exhausted is False
    assert status.pro.used_eur == 0.0


@pytest.mark.asyncio
async def test_pro_spend_exhausts_pro_allowance_independently(session_factory, monkeypatch):
    from app.models import Tenant, TokenUsage
    from app.domains.usage.services import token_tracker

    tid, uid = uuid.uuid4(), uuid.uuid4()
    pro_model = next(e for e in CATALOGUE if model_tier(e.id) == "pro")

    async with session_factory() as session:
        session.add(Tenant(
            id=tid, slug="pro-spender", name="Pro Spender",
            plus_allowance_eur_per_seat=6.0, pro_allowance_eur_per_seat=3.0,
        ))
        session.add(TokenUsage(
            tenant_id=tid, user_id=uid, agent_slug="hr", model=pro_model.id,
            input_tokens=0, output_tokens=0, total_tokens=0,
            estimated_cost_usd=10.0, created_at=datetime.now(UTC),
        ))
        await session.commit()

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uid, tid)
    assert status.pro.exhausted is True
    assert status.plus.exhausted is False


@pytest.mark.asyncio
async def test_included_model_spend_does_not_count(session_factory, monkeypatch):
    """Usage of the included model is unmetered. If it counted, a user could be
    locked out of every tier by activity that costs us almost nothing."""
    from app.models import Tenant, TokenUsage
    from app.domains.usage.services import token_tracker

    tid, uid = uuid.uuid4(), uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(
            id=tid, slug="included", name="Included",
            plus_allowance_eur_per_seat=6.0, pro_allowance_eur_per_seat=3.0,
        ))
        session.add(TokenUsage(
            tenant_id=tid, user_id=uid, agent_slug="hr", model=DEFAULT_MODEL,
            input_tokens=0, output_tokens=0, total_tokens=0,
            estimated_cost_usd=99.0, created_at=datetime.now(UTC),
        ))
        await session.commit()

    monkeypatch.setattr(token_tracker, "async_session_factory", session_factory)
    status = await token_tracker.check_premium_allowance(uid, tid)
    assert status.plus.exhausted is False
    assert status.pro.exhausted is False
    assert status.plus.used_eur == 0.0
    assert status.pro.used_eur == 0.0


def test_exhausted_for_checks_the_models_own_tier():
    """The check that matters at call time: a status object's `.plus` and
    `.pro` flags alone are not enough -- the caller needs to know which one
    applies to the specific model in play."""
    from app.domains.usage.services.token_tracker import AllowanceStatus, TierAllowance

    plus_model = next(e for e in CATALOGUE if model_tier(e.id) == "plus")
    pro_model = next(e for e in CATALOGUE if model_tier(e.id) == "pro")

    status = AllowanceStatus(
        plus=TierAllowance(exhausted=True, used_eur=7.0, allowance_eur=6.0),
        pro=TierAllowance(exhausted=False, used_eur=0.0, allowance_eur=3.0),
    )
    assert status.exhausted_for(plus_model.id) is True
    assert status.exhausted_for(pro_model.id) is False
    assert status.exhausted_for(DEFAULT_MODEL) is False


def test_config_is_clamped_to_the_ceiling_regardless_of_allowance():
    """The ceiling is a hard rule, not an allowance-dependent one: it must apply
    even to a tenant with budget left, because the first run is the expensive one."""
    from app.domains.agents.catalogue import DEFAULT_MODEL, is_allowed_for_deep_research
    from app.domains.agents.deep_research import DeepResearchConfig

    cfg = DeepResearchConfig(
        clarification_model="claude-fable-5",
        research_model="gpt-5.6-sol",
        compression_model="claude-opus-4-8",
        final_report_model="mistral-large-2512",
    )
    c = cfg.clamped_to_ceiling()

    for slot in ("clarification_model", "research_model",
                 "compression_model", "final_report_model"):
        assert is_allowed_for_deep_research(getattr(c, slot))
    assert c.research_model == DEFAULT_MODEL


def test_a_capped_research_run_costs_less_than_one_allowance():
    """The property the ceiling exists to guarantee: no single run can blow
    through a seat's monthly allowance before the next check."""
    from app.domains.agents.catalogue import get_entry, is_allowed_for_deep_research
    from app.domains.agents.deep_research import DeepResearchConfig
    from app.core.config import settings

    c = DeepResearchConfig()
    calls = 2 + c.max_researcher_iterations * c.max_concurrent_research_units * c.max_react_tool_calls + 2
    worst = max(
        (5 * e.cost_per_1k_in + 1 * e.cost_per_1k_out)
        for e in CATALOGUE
        if e.cost_per_1k_in is not None and is_allowed_for_deep_research(e.id)
    )
    run_eur = calls * worst * settings.usd_to_eur_rate
    assert run_eur < 3.0, f"worst research run is EUR {run_eur:.2f}, above a EUR 3 allowance"


def test_deep_research_config_downgrades_every_premium_model():
    """Deep research fans out into many calls, so all four model slots must be
    downgraded together -- one missed slot leaks premium spend for the whole run."""
    from app.domains.agents.deep_research import DeepResearchConfig

    premium = next(e for e in CATALOGUE if is_premium_model(e.id)).id
    cfg = DeepResearchConfig(
        clarification_model=premium,
        research_model=premium,
        compression_model=premium,
        final_report_model=premium,
    )
    d = cfg.without_premium_models()

    assert d.clarification_model == DEFAULT_MODEL
    assert d.research_model == DEFAULT_MODEL
    assert d.compression_model == DEFAULT_MODEL
    assert d.final_report_model == DEFAULT_MODEL


def test_downgrade_leaves_included_models_and_other_settings_alone():
    """Downgrading must not silently reset iteration limits or tool config."""
    from app.domains.agents.deep_research import DeepResearchConfig

    cfg = DeepResearchConfig(
        research_model=DEFAULT_MODEL,
        max_researcher_iterations=9,
        search_tools=["web_search", "retrieve"],
    )
    d = cfg.without_premium_models()

    assert d == cfg
    assert d.max_researcher_iterations == 9
    assert d.search_tools == ["web_search", "retrieve"]


def test_every_model_slot_in_the_config_is_covered():
    """If a fifth model slot is added later, this fails until it is downgraded
    too -- otherwise the new slot silently bypasses the allowance."""
    from dataclasses import fields

    from app.domains.agents.deep_research import DeepResearchConfig

    slots = {f.name for f in fields(DeepResearchConfig) if f.name.endswith("_model")}
    premium = next(e for e in CATALOGUE if is_premium_model(e.id)).id
    cfg = DeepResearchConfig(**{s: premium for s in slots})
    d = cfg.without_premium_models()

    leaked = {s for s in slots if is_premium_model(getattr(d, s))}
    assert not leaked, f"model slots not downgraded: {leaked}"
