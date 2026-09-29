"""Per-turn execution context: attribution, propagation, and usage flush."""

import asyncio
from types import SimpleNamespace

import pytest

from app.core.execution_context import (
    ExecutionContext,
    UsageMeterCallback,
    current_context,
    derive_context,
    flush_usage,
    record_usage_from_context,
    reset_execution_context,
    set_execution_context,
)


@pytest.fixture
def record_spy(monkeypatch):
    recorded = []

    async def _spy(**kwargs):
        recorded.append(kwargs)

    monkeypatch.setattr(
        "app.domains.usage.services.token_tracker.record_usage", _spy
    )
    return recorded


def _response(input_tokens=5, output_tokens=3):
    return SimpleNamespace(
        usage_metadata={"input_tokens": input_tokens, "output_tokens": output_tokens}
    )


async def test_record_usage_attributes_to_the_current_context(record_spy):
    token = set_execution_context(ExecutionContext(
        tenant_id="t1", user_id="u1", conversation_id="c1", agent_slug="hr",
    ))
    try:
        record_usage_from_context(_response(), "gpt-4")
    finally:
        await flush_usage()
        reset_execution_context(token)

    assert record_spy == [{
        "user_id": "u1", "agent_slug": "hr", "model": "gpt-4",
        "input_tokens": 5, "output_tokens": 3, "conversation_id": "c1",
        "operation": "llm_call",
    }]


async def test_record_usage_is_a_no_op_outside_a_turn(record_spy):
    record_usage_from_context(_response(), "gpt-4")
    await flush_usage()
    assert record_spy == []


async def test_concurrent_turns_attribute_to_their_own_context(record_spy):
    """Two overlapping turns must never see each other's identity -- the
    bug class a mutable shared config had."""
    results = {}

    async def turn(tag, user_id, agent_slug):
        token = set_execution_context(ExecutionContext(
            user_id=user_id, agent_slug=agent_slug,
        ))
        try:
            await asyncio.sleep(0)  # interleave
            record_usage_from_context(_response(), "m")
            await flush_usage()
            results[tag] = (current_context().user_id, current_context().agent_slug)
        finally:
            reset_execution_context(token)

    await asyncio.gather(turn("a", "user-a", "agent-a"), turn("b", "user-b", "agent-b"))

    assert results == {"a": ("user-a", "agent-a"), "b": ("user-b", "agent-b")}
    assert {r["user_id"] for r in record_spy} == {"user-a", "user-b"}


async def test_detached_tasks_inherit_the_turn_context(record_spy):
    """spawn_background-style create_task copies ContextVars -- a memory
    write or usage record kicked off mid-turn still bills to this turn."""
    async def detached():
        record_usage_from_context(_response(input_tokens=9), "m")

    token = set_execution_context(ExecutionContext(user_id="u1", agent_slug="chat"))
    try:
        await asyncio.create_task(detached())
    finally:
        reset_execution_context(token)

    assert record_spy[0]["user_id"] == "u1"


async def test_flush_waits_for_pending_usage_writes(monkeypatch):
    finished = asyncio.Event()

    async def slow_record(**_kw):
        await asyncio.sleep(0.05)
        finished.set()

    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", slow_record)

    ctx = ExecutionContext(user_id="u1", agent_slug="chat")
    token = set_execution_context(ctx)
    try:
        record_usage_from_context(_response(), "m")
        assert not finished.is_set()
        await flush_usage()
        assert finished.is_set()
    finally:
        reset_execution_context(token)


async def test_flush_usage_publishes_the_turn_cost_total(monkeypatch):
    emitted = []
    monkeypatch.setattr(
        "app.core.tracing.record_cost_total",
        lambda trace_id, total: emitted.append((trace_id, total)),
    )
    ctx = ExecutionContext(trace_id="trace-1")
    token = set_execution_context(ctx)
    try:
        ctx.usage.add_cost(operation="llm_call", model="m", cost_status="priced",
                           provider_cost_eur=0.01, billed_cost_eur=0.02)
        ctx.usage.add_cost(operation="web_search", model="web_search", cost_status="priced",
                           provider_cost_eur=0.005, billed_cost_eur=0.01)
        ctx.usage.add_cost(operation="embed", model="x", cost_status="unpriced",
                           provider_cost_eur=None, billed_cost_eur=None)
        await flush_usage()
    finally:
        reset_execution_context(token)

    assert len(emitted) == 1
    trace_id, total = emitted[0]
    assert trace_id == "trace-1"
    assert total["steps"] == 3
    assert total["provider_cost_eur"] == 0.015
    assert total["billed_cost_eur"] == 0.03
    assert total["unpriced_steps"] == 1
    assert [s["operation"] for s in total["step_details"]] == ["llm_call", "web_search", "embed"]


async def test_flush_usage_publishes_nothing_without_cost_records(monkeypatch):
    emitted = []
    monkeypatch.setattr(
        "app.core.tracing.record_cost_total",
        lambda trace_id, total: emitted.append((trace_id, total)),
    )
    token = set_execution_context(ExecutionContext(trace_id="trace-1"))
    try:
        await flush_usage()
    finally:
        reset_execution_context(token)
    assert emitted == []


def test_derive_context_overrides_fields_but_shares_the_ledger():
    ctx = ExecutionContext(user_id="u1", agent_slug="chat", channel="chat")
    token = set_execution_context(ctx)
    try:
        derived = derive_context(agent_slug="hr", channel="workflow")
        assert derived.agent_slug == "hr"
        assert derived.channel == "workflow"
        assert derived.user_id == "u1"
        assert derived.usage is ctx.usage
        assert derived.budget is ctx.budget
        assert derived.cancel is ctx.cancel
    finally:
        reset_execution_context(token)


def test_execution_budget_try_consume():
    ctx = ExecutionContext()
    ctx.budget.limits["tool_calls"] = 2
    assert ctx.budget.try_consume("tool_calls")
    assert ctx.budget.try_consume("tool_calls")
    assert not ctx.budget.try_consume("tool_calls")
    assert ctx.budget.remaining("tool_calls") == 0
    # Unmetered dimensions are unbounded.
    assert ctx.budget.try_consume("other")


async def test_usage_meter_callback_records_wrapped_calls(record_spy):
    token = set_execution_context(ExecutionContext(user_id="u1", agent_slug="eval-agent"))
    try:
        msg = SimpleNamespace(
            usage_metadata={"input_tokens": 20, "output_tokens": 4}
        )
        result = SimpleNamespace(generations=[[SimpleNamespace(message=msg)]])
        await UsageMeterCallback("judge-model").on_llm_end(result)
        await flush_usage()
    finally:
        reset_execution_context(token)

    assert record_spy == [{
        "user_id": "u1", "agent_slug": "eval-agent", "model": "judge-model",
        "input_tokens": 20, "output_tokens": 4, "conversation_id": None,
        "operation": "llm_call",
    }]


def test_context_defaults_are_per_turn_not_shared():
    """Mutable members must be per-context instances -- a shared accumulator
    or cancel token would leak one turn's state into every other turn."""
    a, b = ExecutionContext(), ExecutionContext()
    assert a.usage is not b.usage
    assert a.budget is not b.budget
    assert a.cancel is not b.cancel
