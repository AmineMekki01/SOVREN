import uuid

import pytest
from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.domains.chat.services import credits as credits_module
from app.core.config import settings
from app.core.pricing import credits_to_eur
from app.main import app as fastapi_app
from app.models import AgentSettings, TenantCreditPlan, Tenant, TokenUsage
from tests.conftest import DEFAULT_TEST_TENANT, seed_runtime

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def credit_chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    # get_tenant_credit_plan/reserve_tenant_credit/release_tenant_credit_reservation/
    # maybe_alert_* now live in credits.py and resolve async_session_factory from
    # their own module globals, not chat_module's -- patch both.
    monkeypatch.setattr(credits_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    # token_tracker.py imports tenant_scoped_session at module level (not
    # locally inside the function), so it has its own already-bound name --
    # patching the source module above doesn't reach it.
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return GenericFakeChatModel(messages=iter([AIMessage(content="Hello from the fake agent")]))

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)
    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(slug="hr", name="HR", agent_type="standard", is_published=True))
        await session.commit()

    agent_registry = {"hr": AgentSpec(slug="hr", name="HR", description="HR", system_prompt="You are HR.", tools=[])}
    agent_settings = {"hr": {"model": None, "system_prompt": None, "connected_sources": None}}

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings))
    fastapi_app.state.runtime = runtime
    yield session_factory
    fastapi_app.state.runtime = None


@pytest.fixture
async def default_tenant_row(session_factory):
    """auth_headers' user is stamped with DEFAULT_TEST_TENANT (see
    conftest.py's _default_tenant_context) but no matching tenants row
    exists by default -- needed since TenantCreditPlan/TokenUsage FK to it.
    Same pattern as tests/platform/test_platform_usage.py's fixture of the
    same name."""
    async with session_factory() as session:
        session.add(Tenant(id=DEFAULT_TEST_TENANT, slug="default-test", name="Default Test Co"))
        await session.commit()
    return DEFAULT_TEST_TENANT


async def _seed_plan_and_spend(session_factory, tenant_id, *, monthly_credits, spend_usd, overage_enabled=False):
    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=tenant_id, monthly_credits=monthly_credits, overage_enabled=overage_enabled))
        session.add(TokenUsage(
            tenant_id=tenant_id, user_id=uuid.uuid4(), agent_slug="hr", model="test-model",
            input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_usd=spend_usd,
        ))
        await session.commit()


async def test_turn_is_blocked_with_a_placeholder_when_credits_are_exhausted(client, auth_headers, credit_chat_env, default_tenant_row):
    session_factory = credit_chat_env
    # Plan of 100 credits ($1.00); already spent $1.00 -- fully exhausted, overage off.
    await _seed_plan_and_spend(session_factory, default_tenant_row, monthly_credits=100, spend_usd=credits_to_eur(100) / settings.usd_to_eur_rate)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={"content": "hello", "agent": "hr"},
    )
    assert res.status_code == 200
    assert "Hello from the fake agent" not in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["status"] == "blocked"
    assert "credits" in assistant["content"].lower()


async def test_turn_is_blocked_when_monthly_credits_is_explicitly_zero(client, auth_headers, credit_chat_env, default_tenant_row):
    """A plan that exists with monthly_credits=0 means the admin explicitly
    zeroed the tenant's allotment -- that must block immediately, not read
    as "no cap configured" (which is what plan=None already means)."""
    session_factory = credit_chat_env
    await _seed_plan_and_spend(session_factory, default_tenant_row, monthly_credits=0, spend_usd=0.0)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={"content": "hello", "agent": "hr"},
    )
    assert res.status_code == 200
    assert "Hello from the fake agent" not in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["status"] == "blocked"


async def test_turn_is_blocked_even_when_a_legacy_overage_flag_is_enabled(client, auth_headers, credit_chat_env, default_tenant_row):
    session_factory = credit_chat_env
    await _seed_plan_and_spend(
        session_factory, default_tenant_row, monthly_credits=100, spend_usd=credits_to_eur(100) / settings.usd_to_eur_rate, overage_enabled=True,
    )

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={"content": "hello", "agent": "hr"},
    )
    assert res.status_code == 200
    assert "Hello from the fake agent" not in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["status"] == "blocked"


async def test_turn_under_cap_reserves_and_then_releases_its_credit_claim(
    client, auth_headers, credit_chat_env, default_tenant_row,
):
    """End-to-end: a normal turn well under cap must not leave a stale
    reservation behind once it finishes -- the finally-release has to
    actually fire on the real streaming path, not just in isolation."""
    session_factory = credit_chat_env
    await _seed_plan_and_spend(session_factory, default_tenant_row, monthly_credits=100000, spend_usd=0.0)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={"content": "hello", "agent": "hr"},
    )
    assert res.status_code == 200
    assert "Hello from the fake agent" in res.text

    async with session_factory() as session:
        from sqlalchemy import select
        plan = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == default_tenant_row))
        assert plan.reserved_eur == pytest.approx(0.0)


async def test_turn_estimates_correctly_for_auto_mode_on_a_reasoning_capable_model(
    client, auth_headers, credit_chat_env, default_tenant_row,
):
    """estimate_message_cost_usd only knows quick/mid/deep -- "auto" (the
    request default, see ChatRequest.mode) has to be resolved to one of those
    before it reaches that function, or indexing REASONING_OUTPUT_MULTIPLIER
    raises KeyError. That branch is only reached for a model with
    supports_reasoning_effort=True, which the shared fixture's default model
    (mistral-large-2512) isn't -- hence the dedicated model override here."""
    session_factory = credit_chat_env
    tenant_registry, _ = fastapi_app.state.runtime._tenant_graphs[DEFAULT_TEST_TENANT]
    tenant_registry["hr"] = AgentSpec(
        slug="hr", name="HR", description="HR", system_prompt="You are HR.", tools=[],
        default_model="gpt-5.6-luna",
    )
    await _seed_plan_and_spend(session_factory, default_tenant_row, monthly_credits=100000, spend_usd=0.0)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={"content": "hello", "agent": "hr"},
    )
    assert res.status_code == 200
    assert "event: error" not in res.text
    assert "Hello from the fake agent" in res.text


async def test_concurrent_turns_only_send_one_cutoff_alert(monkeypatch, session_factory, default_tenant_row):
    """Regression: two turns racing (double-submit, retry) can both fetch
    the plan with cutoff_alerted_at=None before either commits. The claim
    must be atomic at the DB level, or both send a duplicate alert."""
    from unittest.mock import AsyncMock

    monkeypatch.setattr(credits_module, "tenant_scoped_session", session_factory)
    notify = AsyncMock()
    monkeypatch.setattr(credits_module, "send_credit_alert", notify)

    async with session_factory() as session:
        plan = TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=100, overage_enabled=False)
        session.add(plan)
        await session.commit()
        await session.refresh(plan)

    import asyncio
    await asyncio.gather(
        credits_module.maybe_alert_cutoff(plan),
        credits_module.maybe_alert_cutoff(plan),
    )

    assert notify.call_count == 1


async def test_reserve_tenant_credit_lets_only_one_of_two_concurrent_reservations_through(
    monkeypatch, session_factory, default_tenant_row,
):
    """Regression: two concurrent requests reading the same pre-write spend
    total must not both be able to reserve headroom that only fits one of
    them -- the UPDATE...WHERE has to serialize concurrent reservations
    against each other, not just guard against a later read."""
    monkeypatch.setattr(credits_module, "tenant_scoped_session", session_factory)

    async with session_factory() as session:
        plan = TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=100, overage_enabled=False)
        session.add(plan)
        await session.commit()

    cap_eur = credits_to_eur(100)
    used_eur = cap_eur * 0.4       # 40% already recorded
    estimate_eur = cap_eur * 0.35  # each request's estimated cost is 35% -- one fits (75%), two don't (110%)

    import asyncio
    results = await asyncio.gather(
        credits_module.reserve_tenant_credit(default_tenant_row, used_eur, estimate_eur, cap_eur),
        credits_module.reserve_tenant_credit(default_tenant_row, used_eur, estimate_eur, cap_eur),
    )

    assert sorted(results) == [False, True]

    async with session_factory() as session:
        from sqlalchemy import select
        refreshed = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == default_tenant_row))
        assert refreshed.reserved_eur == pytest.approx(estimate_eur)


async def test_release_tenant_credit_reservation_frees_the_claimed_headroom(
    monkeypatch, session_factory, default_tenant_row,
):
    monkeypatch.setattr(credits_module, "tenant_scoped_session", session_factory)

    async with session_factory() as session:
        plan = TenantCreditPlan(tenant_id=default_tenant_row, monthly_credits=100, overage_enabled=False)
        session.add(plan)
        await session.commit()

    cap_eur = credits_to_eur(100)
    estimate_eur = cap_eur * 0.3

    reserved = await credits_module.reserve_tenant_credit(default_tenant_row, 0.0, estimate_eur, cap_eur)
    assert reserved is True

    await credits_module.release_tenant_credit_reservation(default_tenant_row, estimate_eur)

    async with session_factory() as session:
        from sqlalchemy import select
        refreshed = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == default_tenant_row))
        assert refreshed.reserved_eur == pytest.approx(0.0)

    # And a second request can now claim the freed headroom.
    reserved_again = await credits_module.reserve_tenant_credit(default_tenant_row, 0.0, estimate_eur, cap_eur)
    assert reserved_again is True
