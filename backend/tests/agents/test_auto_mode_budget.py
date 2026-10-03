"""Auto-mode context budgeting: one resolved mode drives every decision."""

import uuid

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.graph.context import PROFILE_DEEP, PROFILE_MID, PROFILE_QUICK, auto_select_mode
from app.domains.agents.graph.builder import _route_from_agent, make_agent_node
from app.domains.agents.runtime.registry import AgentSpec

pytestmark = pytest.mark.asyncio

WINDOW = 10_000
MODEL = "gpt-5.6-luna"  # catalogue entry with supports_reasoning_effort=True


class _FakeChat:
    def __init__(self, captured):
        self._captured = captured

    def bind_tools(self, tools, **kwargs):
        self._captured["bound_tools"].append(
            [getattr(t, "name", str(t)) for t in tools]
        )
        return self

    def get_num_tokens(self, text):
        return len(text or "")

    async def ainvoke(self, messages, **kwargs):
        self._captured["invocations"].append(list(messages))
        return AIMessage(content="done")


async def _async_return(value):
    return value


@pytest.fixture
def captured(monkeypatch):
    calls = {"chat_model_kwargs": [], "invocations": [], "mode_events": [], "bound_tools": []}

    def fake_get_chat_model(model, temperature=0.3, reasoning_effort=None):
        calls["chat_model_kwargs"].append(
            {"model": model, "reasoning_effort": reasoning_effort}
        )
        return _FakeChat(calls)

    monkeypatch.setattr(graph_module, "get_chat_model", fake_get_chat_model)
    monkeypatch.setattr(
        graph_module,
        "resolve_runtime_context_window",
        lambda model: _async_return(WINDOW),
    )
    monkeypatch.setattr(
        graph_module, "resolve_agent_model", lambda model: _async_return(model)
    )
    monkeypatch.setattr(
        graph_module, "maintain_history_summary", lambda *a, **kw: _async_return(None)
    )
    monkeypatch.setattr(
        graph_module,
        "record_mode_resolution",
        lambda trace_id, **kw: calls["mode_events"].append(kw),
    )
    return calls


def _spec() -> AgentSpec:
    return AgentSpec(
        slug="test-agent",
        name="Test",
        description="",
        system_prompt="You are a test agent.",
        default_model=MODEL,
        tools=[],
    )


def _state(message: str, mode: str | None, **extra) -> dict:
    return {
        "messages": [HumanMessage(content=message)],
        "mode": mode,
        "step_count": 0,
        **extra,
    }


async def _run(captured, message: str, mode: str | None = "auto", **extra):
    node = make_agent_node(_spec(), registry={})
    result = await node(_state(message, mode, **extra))
    return result


def _effort_calls(captured):
    return [c["reasoning_effort"] for c in captured["chat_model_kwargs"]]


async def test_auto_to_quick_uses_quick_profile_and_effort(captured):
    result = await _run(captured, "hi")

    assert result["mode"] == "quick"
    assert result["effective_mode"] == "quick"
    assert "low" in _effort_calls(captured)
    event = captured["mode_events"][0]
    assert event["requested_mode"] == "auto"
    assert event["effective_mode"] == "quick"
    # The resolved quick profile, not the auto default, set the history budget.
    sys_tokens = captured["invocations"][0][0]  # system message
    remaining = WINDOW - len(sys_tokens.content) - int(WINDOW * PROFILE_QUICK.response_reserve_ratio)
    assert event["history_budget"] == min(remaining, int(WINDOW * PROFILE_QUICK.max_history_ratio))
    assert result["retrieval_budget"] == int(WINDOW * PROFILE_QUICK.max_retrieval_ratio)


async def test_auto_to_mid_uses_mid_profile_and_effort(captured):
    message = "How does the expense reimbursement process work and what are the limits per category?"
    assert auto_select_mode(message) == "mid"

    result = await _run(captured, message)

    assert result["effective_mode"] == "mid"
    assert "medium" in _effort_calls(captured)
    event = captured["mode_events"][0]
    assert event["effective_mode"] == "mid"
    assert event["history_budget"] <= int(WINDOW * PROFILE_MID.max_history_ratio)


async def test_auto_to_deep_uses_deep_profile_effort_and_reflection(captured):
    message = "Analyze and explain in detail `code.py` the algorithm implementation and why it works"
    assert auto_select_mode(message) == "deep"

    result = await _run(captured, message)

    assert result["effective_mode"] == "deep"
    assert "high" in _effort_calls(captured)
    event = captured["mode_events"][0]
    assert event["effective_mode"] == "deep"
    assert event["history_budget"] <= int(WINDOW * PROFILE_DEEP.max_history_ratio)

    # Deep mode routes to the reflection node once.
    routed = _route_from_agent({**_state(message, "auto"), **result})
    assert routed == "reflect"


async def test_explicit_mode_is_not_reresolved(captured):
    # A deep-looking query keeps the explicitly chosen quick mode.
    message = "Analyze and explain in detail `code.py` the algorithm implementation and why it works"
    result = await _run(captured, message, mode="quick")

    assert result["mode"] == "quick"
    assert result["effective_mode"] == "quick"
    assert "low" in _effort_calls(captured)
    assert captured["mode_events"][0]["requested_mode"] == "quick"


async def test_deep_mode_data_analysis_gets_analyst_protocol(captured):
    """data_analysis agents get the expert-analyst protocol in deep mode,
    not the generic search-oriented suffix."""
    node = make_agent_node(_spec(), registry={}, agent_type="data_analysis")
    await node(_state("profile these uploaded files", "deep"))

    system = captured["invocations"][0][0].content
    assert "expert analyst" in system
    assert "AUDIT data quality" in system
    assert "search tool again" not in system


async def test_deep_mode_standard_keeps_generic_suffix(captured):
    await _run(captured, "hi", mode="deep")

    system = captured["invocations"][0][0].content
    assert "Think step-by-step" in system


async def test_explicit_deep_keeps_reflection(captured):
    result = await _run(captured, "hi", mode="deep")

    assert result["effective_mode"] == "deep"
    routed = _route_from_agent({**_state("hi", "deep"), **result})
    assert routed == "reflect"


async def test_long_history_summary_recomputes_budget(monkeypatch, captured):
    # A summary that arrives after the first trim must shrink the history
    # allowance instead of pushing the assembled prompt past the window.
    summary = "S" * 8_000
    monkeypatch.setattr(
        graph_module,
        "maintain_history_summary",
        lambda *a, **kw: _async_return(summary),
    )
    history = []
    for i in range(10):
        history += [
            HumanMessage(content=f"question {i} " + "q" * 800),
            AIMessage(content="a" * 800),
        ]
    history.append(HumanMessage(content="latest question"))

    await _run(
        captured,
        "latest question",
        mode="quick",
        messages=history,
        conversation_id=str(uuid.uuid4()),
    )

    event = captured["mode_events"][0]
    sent = captured["invocations"][0]
    sent_tokens = sum(len(m.content or "") for m in sent)
    reserve = int(WINDOW * PROFILE_QUICK.response_reserve_ratio)

    # The recomputed budget fits what is actually left after the summary.
    sys_tokens = len(sent[0].content)
    expected_remaining = max(0, WINDOW - sys_tokens - reserve)
    assert event["history_budget"] == min(
        expected_remaining, int(WINDOW * PROFILE_QUICK.max_history_ratio)
    ) or event["history_budget"] == min(400, expected_remaining)
    assert sent_tokens + reserve <= WINDOW


async def test_overrun_keeps_only_last_user_message(monkeypatch, captured):
    # When system + reserve alone exceed the window the node must not
    # silently overshoot: history drops to the last user message and the
    # overrun is recorded in the trace event.
    monkeypatch.setattr(
        graph_module,
        "resolve_runtime_context_window",
        lambda model: _async_return(2_000),
    )
    monkeypatch.setattr(
        graph_module,
        "maintain_history_summary",
        lambda *a, **kw: _async_return("S" * 5_000),
    )
    history = [HumanMessage(content="old " + "q" * 300), AIMessage(content="a" * 300)]
    history.append(HumanMessage(content="latest question"))

    await _run(
        captured,
        "latest question",
        mode="quick",
        messages=history,
        conversation_id=str(uuid.uuid4()),
    )

    event = captured["mode_events"][0]
    sent = captured["invocations"][0]
    assert event["context_overrun"] is True
    assert event["history_budget"] == 0
    assert len(sent) == 2
    assert sent[-1].content == "latest question"


async def test_search_history_bound_only_when_turns_fold(captured):
    # Long history under a small quick budget folds turns out of the prompt;
    # only then should the model see the recall tool.
    history = []
    for _ in range(10):
        history += [HumanMessage(content="q" * 700), AIMessage(content="a" * 700)]
    history.append(HumanMessage(content="latest question"))

    await _run(captured, "latest question", mode="quick", messages=history)
    assert "search_history" in captured["bound_tools"][-1]


async def test_search_history_not_bound_without_folding(captured):
    await _run(captured, "hi", mode="quick")

    for bound in captured["bound_tools"]:
        assert "search_history" not in bound


async def test_retrieval_budget_scales_with_top_k(monkeypatch):
    from app.domains.knowledge.services.rag import MAX_CHUNK_TOKENS

    seen = {}

    async def fake_retrieve(_query, *, source_ids, top_k=5, citation_registry=None, budget=None):
        seen["budget"] = budget
        return "text", []

    monkeypatch.setattr(graph_module, "_retrieve_and_format", fake_retrieve)

    node = graph_module.make_tools_node(
        agent_settings={"hr": {"connected_sources": ["s1"], "retrieval_top_k": 3}}
    )
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "retrieve", "args": {"query": "x"}}])
        ],
        "current_agent": "hr",
        "retrieval_budget": 10_000,
    }
    await node(state)

    # min(top_k * MAX_CHUNK_TOKENS, mode allowance) -> 3300 vs 10000.
    assert seen["budget"] == 3 * MAX_CHUNK_TOKENS


async def test_search_history_returns_matching_persisted_messages(
    session_factory, create_test_user
):
    from app.models import Conversation, Message

    user = await create_test_user("hist@example.com", "pass123")
    async with session_factory() as session:
        convo = Conversation(user_id=user.id, title="history convo")
        session.add(convo)
        await session.flush()
        session.add(Message(conversation_id=convo.id, role="user", content="the wifi code is hunter2"))
        session.add(Message(conversation_id=convo.id, role="assistant", content="noted, thanks"))
        await session.commit()
        convo_id = convo.id

    node = graph_module.make_tools_node(agent_settings={})
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_history", "args": {"query": "wifi"}}])
        ],
        "current_agent": "hr",
        "conversation_id": str(convo_id),
    }
    result = await node(state)

    content = result["messages"][0].content
    assert "hunter2" in content
    assert "noted" not in content


async def test_search_history_no_match(session_factory, create_test_user):
    from app.models import Conversation, Message

    user = await create_test_user("hist2@example.com", "pass123")
    async with session_factory() as session:
        convo = Conversation(user_id=user.id, title="empty convo")
        session.add(convo)
        await session.flush()
        session.add(Message(conversation_id=convo.id, role="user", content="hello"))
        await session.commit()
        convo_id = convo.id

    node = graph_module.make_tools_node(agent_settings={})
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_history", "args": {"query": "zebra"}}])
        ],
        "current_agent": "hr",
        "conversation_id": str(convo_id),
    }
    result = await node(state)

    assert "No earlier messages matched" in result["messages"][0].content
