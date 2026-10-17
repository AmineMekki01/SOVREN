"""Per-turn budget enforcement and cancellation behavior.

Regression coverage for tool calls that used to bypass the step limit and
for execute-code batches that used to undercount concurrent launches.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage
from langgraph.graph import END

import app.domains.agents.graph.builder as graph_module
import app.domains.agents.specialties.deep_research as dr_module
from app.core.execution_context import (
    ExecutionContext,
    reset_execution_context,
    set_execution_context,
)
from app.domains.agents.graph.budgets import (
    DATA_ANALYSIS_DEEP_BUDGET,
    DEEP_BUDGET,
    MID_BUDGET,
    QUICK_BUDGET,
    loop_budget,
)

MAX_EXECUTE_CALLS_PER_TURN = MID_BUDGET.execute_calls

pytestmark = pytest.mark.asyncio


def _calling_ai(*calls: tuple[str, dict]) -> AIMessage:
    return AIMessage(content="", tool_calls=[
        {"id": f"call_{i}", "name": name, "args": args}
        for i, (name, args) in enumerate(calls)
    ])


def _tools_state(tool_calls_msg: AIMessage, **overrides) -> dict:
    state = {
        "messages": [tool_calls_msg],
        "current_agent": "general",
        "sources": [],
        "user_id": "user-1",
        "conversation_id": "conv-1",
        "trace_id": None,
    }
    state.update(overrides)
    return state


def _agent_state(step_count: int, *, with_tool_calls: bool) -> dict:
    msg = _calling_ai(("web_search", {"query": "x"})) if with_tool_calls else AIMessage(content="done")
    return {"messages": [msg], "step_count": step_count, "mode": "auto"}


def test_route_enforces_step_limit_before_tool_calls():
    """A model emitting tool calls past the step limit must not loop
    forever: the budget check runs before the tool-call check and ends the
    turn through the controlled terminal node."""
    state = _agent_state(9, with_tool_calls=True)
    assert graph_module._route_from_agent(state) == "turn_end"


def test_route_ends_cleanly_when_limit_hit_without_tool_calls():
    state = _agent_state(9, with_tool_calls=False)
    assert graph_module._route_from_agent(state) == END


def test_route_under_limit_still_dispatches_tools():
    state = _agent_state(3, with_tool_calls=True)
    assert graph_module._route_from_agent(state) == "tools"


def test_analysis_completion_retries_respect_the_step_limit():
    state = {**_agent_state(9, with_tool_calls=False), "agent_type": "data_analysis",
             "effective_mode": "mid", "_analysis_needs_completion": True}
    assert graph_module._route_from_agent(state) == "turn_end"


def test_analysis_completes_deliverables_before_reflection_or_delegation():
    state = {**_agent_state(3, with_tool_calls=False), "agent_type": "data_analysis",
             "effective_mode": "deep", "_analysis_needs_completion": True,
             "current_agent": "analyst", "orchestrator_agent": "chat"}
    assert graph_module._route_from_agent(state) == "complete"


async def test_analysis_limit_is_explicit_about_incomplete_delivery():
    result = await graph_module.make_turn_end_node()({"agent_type": "data_analysis"})
    assert "analysis is incomplete" in result["response_text"]
    assert "partial results" in result["response_text"]


def test_route_goes_to_turn_end_when_cancelled():
    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        ctx.cancel.cancel()
        assert graph_module._route_from_agent(_agent_state(0, with_tool_calls=True)) == "turn_end"
        assert graph_module._route_from_agent(_agent_state(0, with_tool_calls=False)) == "turn_end"
    finally:
        reset_execution_context(token)


async def test_loop_budget_matrix():
    """Budgets are a property of the agent type, tightened by mode: the
    analyst gets the largest allowance in deep mode since its job is many
    code calls by design."""
    assert loop_budget("standard", "quick") == QUICK_BUDGET
    assert loop_budget("data_analysis", "quick") == QUICK_BUDGET
    assert loop_budget("standard", "mid") == MID_BUDGET
    assert loop_budget("standard", "deep") == DEEP_BUDGET
    assert loop_budget("data_analysis", "deep") == DATA_ANALYSIS_DEEP_BUDGET
    # unresolved/unknown inputs fall back to the mid budget
    assert loop_budget(None, "auto") == MID_BUDGET
    assert loop_budget("data_analysis", "mid") == MID_BUDGET


async def test_route_uses_agent_type_step_budget():
    """A data_analysis agent in deep mode keeps working past the generic
    step cap; other agents are still cut at their own budget."""
    analyst = {**_agent_state(9, with_tool_calls=True),
               "agent_type": "data_analysis", "effective_mode": "deep"}
    assert graph_module._route_from_agent(analyst) == "tools"

    exhausted = {**analyst, "step_count": DATA_ANALYSIS_DEEP_BUDGET.steps + 1}
    assert graph_module._route_from_agent(exhausted) == "turn_end"

    standard = {**_agent_state(9, with_tool_calls=True),
                "agent_type": "standard", "effective_mode": "mid"}
    assert graph_module._route_from_agent(standard) == "turn_end"


async def test_execute_code_limit_uses_agent_type_budget(monkeypatch):
    """The analyst's higher execute_code cap applies when the tools node
    sees the agent type in state."""
    launched = []

    async def fake_run_execute_code(code, dataframe_refs):
        launched.append(code)
        return "ok", {}

    monkeypatch.setattr(graph_module, "run_execute_code", fake_run_execute_code)

    node = graph_module.make_tools_node(agent_settings={"general": {"selected_tools": ["execute_code"]}})
    state = _tools_state(
        _calling_ai(("execute_code", {"code": "print(1)"})),
        agent_type="data_analysis",
        effective_mode="deep",
        _execute_code_calls=MID_BUDGET.execute_calls,  # 10 used; mid would reject
    )
    result = await node(state)

    assert len(launched) == 1
    assert all("Execution limit reached" not in m.content for m in result["messages"])


async def test_turn_end_reports_budget_exhaustion():
    node = graph_module.make_turn_end_node()
    result = await node(_agent_state(9, with_tool_calls=True))
    assert result["messages"][0].content
    assert result["response_text"] == result["messages"][0].content


async def test_turn_end_reports_cancellation():
    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        ctx.cancel.cancel()
        result = await graph_module.make_turn_end_node()(_agent_state(0, with_tool_calls=True))
        assert "stopped" in result["messages"][0].content.lower()
    finally:
        reset_execution_context(token)


async def test_execute_code_batch_counts_every_call_and_rejects_overflow(monkeypatch):
    """A single step requesting more execute_code calls than the limit must
    launch only the remaining quota: every call counts, and overflow calls
    are rejected before the sandbox is touched."""
    launched = []

    async def fake_run_execute_code(code, dataframe_refs):
        launched.append(code)
        return "ok", {}

    monkeypatch.setattr(graph_module, "run_execute_code", fake_run_execute_code)

    over = 3
    batch = [("execute_code", {"code": f"print({i})"}) for i in range(MAX_EXECUTE_CALLS_PER_TURN + over)]
    node = graph_module.make_tools_node(agent_settings={"general": {"selected_tools": ["execute_code"]}})
    result = await node(_tools_state(_calling_ai(*batch)))

    assert len(launched) == MAX_EXECUTE_CALLS_PER_TURN
    assert result["_execute_code_calls"] == MAX_EXECUTE_CALLS_PER_TURN + over

    rejected = [m for m in result["messages"] if "Execution limit reached" in m.content]
    assert len(rejected) == over


async def test_execute_code_limit_carries_across_steps(monkeypatch):
    """Calls in later steps only get the slots left by earlier steps."""
    launched = []

    async def fake_run_execute_code(code, dataframe_refs):
        launched.append(code)
        return "ok", {}

    monkeypatch.setattr(graph_module, "run_execute_code", fake_run_execute_code)

    node = graph_module.make_tools_node(agent_settings={"general": {"selected_tools": ["execute_code"]}})
    state = _tools_state(
        _calling_ai(("execute_code", {"code": "print(1)"}), ("execute_code", {"code": "print(2)"})),
        _execute_code_calls=MAX_EXECUTE_CALLS_PER_TURN - 1,
    )
    result = await node(state)

    assert len(launched) == 1
    assert result["_execute_code_calls"] == MAX_EXECUTE_CALLS_PER_TURN + 1
    contents = [m.content for m in result["messages"]]
    assert sum("Execution limit reached" in c for c in contents) == 1


async def test_cancelled_context_blocks_tool_side_effects(monkeypatch):
    """Once the turn is cancelled, queued tool calls must not start
    external calls — the dispatch returns a cancellation result instead."""
    invoked = False

    async def fake_execute_code(code, dataframe_refs):
        nonlocal invoked
        invoked = True
        return "ok", {}

    monkeypatch.setattr(graph_module, "run_execute_code", fake_execute_code)

    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        ctx.cancel.cancel()
        node = graph_module.make_tools_node(agent_settings={"general": {"selected_tools": ["execute_code"]}})
        result = await node(_tools_state(_calling_ai(("execute_code", {"code": "print(1)"}))))
    finally:
        reset_execution_context(token)

    assert invoked is False
    assert "cancelled" in result["messages"][0].content.lower()


def _supervisor_state() -> dict:
    return {
        "supervisor_messages": [AIMessage(content="", tool_calls=[
            {"id": "r1", "name": "ConductResearch", "args": {"research_topic": "t"}},
        ])],
        "research_iterations": 0,
        "research_brief": "brief",
    }


async def test_supervisor_stops_when_turn_runs_out_of_time():
    """Wall-clock bound: a research turn that has exceeded its configured
    duration stops delegating and falls through to report writing."""
    import time as _time

    ctx = ExecutionContext(started_at=_time.monotonic() - 7200)
    token = set_execution_context(ctx)
    try:
        dr_config = dr_module.DeepResearchConfig(max_duration_seconds=60)
        cmd = await dr_module.supervisor_tools(_supervisor_state(), dr_config)
        assert cmd.goto == END
    finally:
        reset_execution_context(token)


async def test_supervisor_continues_within_time_budget(monkeypatch):
    async def fake_researcher_invoke(state, config=None):
        return {"compressed_research": "notes", "sources": []}

    stub_builder = MagicMock()
    stub_builder.compile.return_value = MagicMock(ainvoke=AsyncMock(side_effect=fake_researcher_invoke))
    monkeypatch.setattr(dr_module, "_build_researcher_subgraph", lambda _cfg: stub_builder)

    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        dr_config = dr_module.DeepResearchConfig(max_duration_seconds=3600)
        cmd = await dr_module.supervisor_tools(_supervisor_state(), dr_config)
        assert cmd.goto != END
    finally:
        reset_execution_context(token)


async def test_supervisor_stops_when_turn_cancelled():
    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        ctx.cancel.cancel()
        cmd = await dr_module.supervisor_tools(
            _supervisor_state(), dr_module.DeepResearchConfig()
        )
        assert cmd.goto == END
    finally:
        reset_execution_context(token)
