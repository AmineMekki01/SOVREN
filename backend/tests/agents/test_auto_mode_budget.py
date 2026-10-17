"""Auto-mode context budgeting: one resolved mode drives every decision."""

import uuid
from dataclasses import replace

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
        self._captured["invoke_kwargs"].append(kwargs)
        return AIMessage(content="done")


async def _async_return(value):
    return value


@pytest.fixture
def captured(monkeypatch):
    calls = {"chat_model_kwargs": [], "invocations": [], "mode_events": [], "bound_tools": [], "invoke_kwargs": []}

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
    # Keep total summary + fixed grounding overhead at the original stress
    # level. The byte-counting fake deliberately treats each char as a token.
    summary = "S" * (6_500 - len(graph_module.grounding_context({})))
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

    # Tool definitions, wire framing and safety also consume the remaining
    # allowance; the current question and summary both survive.
    assert event["history_budget"] < min(
        WINDOW - len(sent[0].content) - reserve, int(WINDOW * PROFILE_QUICK.max_history_ratio)
    )
    assert sent[-1].content == "latest question"
    assert summary in sent[0].content
    assert sent_tokens + reserve + 256 <= WINDOW


async def test_overrun_stops_before_a_provider_call(monkeypatch, captured):
    # A summary/system prompt that leaves no room for the current question
    # must produce a controlled failure instead of an oversized model call.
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

    result = await _run(
        captured,
        "latest question",
        mode="quick",
        messages=history,
        conversation_id=str(uuid.uuid4()),
    )

    event = captured["mode_events"][0]
    assert event["context_overrun"] is True
    assert event["history_budget"] == 0
    assert captured["invocations"] == []
    assert "exceed" in result["_context_error"]
    assert _route_from_agent(result) == "turn_end"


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


async def test_upload_disabled_agent_keeps_project_instructions_but_receives_no_file_context(monkeypatch, captured):
    from unittest.mock import AsyncMock

    inspect = AsyncMock()
    monkeypatch.setattr(graph_module, "run_schema_inspect", inspect)
    node = make_agent_node(
        _spec(), registry={}, agent_type="data_analysis",
        settings_map={"test-agent": {"allow_uploads": False}},
    )
    await node(_state("describe the project", "quick",
        project_context="Approved project instructions",
        project_file_context="PRIVATE FILE CONTENT",
        pending_attachments=[{"filename": "private.csv"}],
    ))
    inspect.assert_not_awaited()
    sent = captured["invocations"][0][0].content
    assert "Approved project instructions" in sent
    assert "PRIVATE FILE CONTENT" not in sent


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

    node = graph_module.make_tools_node(agent_settings={"hr": {}})
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_history", "args": {"query": "wifi"}}])
        ],
        "current_agent": "hr",
        "_history_recall_enabled": True,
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

    node = graph_module.make_tools_node(agent_settings={"hr": {}})
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "search_history", "args": {"query": "zebra"}}])
        ],
        "current_agent": "hr",
        "_history_recall_enabled": True,
        "conversation_id": str(convo_id),
    }
    result = await node(state)

    assert "No earlier messages matched" in result["messages"][0].content


async def test_mode_selection_uses_clean_request_not_reference_text(captured):
    result = await _run(captured, "deep analysis architecture debug " * 100,
                        user_request="hi")
    assert result["effective_mode"] == "quick"
    assert captured["invoke_kwargs"][0] == {"max_completion_tokens": 1000}


async def test_large_tool_schema_stops_before_provider_call(captured):
    spec = _spec()
    spec = replace(spec, tools=["web_search"])
    node = make_agent_node(spec, registry={}, settings_map={spec.slug: {
        "tool_definitions": {"web_search": {"description": "s" * WINDOW * 2}},
    }})
    result = await node(_state("hi", "quick"))
    assert result["_context_error"]
    assert captured["invocations"] == []


async def test_file_tools_require_manifest_and_upload_permission(captured):
    manifest = [{"id": str(uuid.uuid4()), "filename": "policy.pdf", "status": "ready"}]
    enabled = make_agent_node(_spec(), registry={})
    result = await enabled(_state("hi", "quick", file_manifest=manifest))
    assert result["_file_tools_enabled"] is True
    assert {"search_files", "read_file_section"}.issubset(captured["bound_tools"][-1])
    captured["bound_tools"].clear()
    disabled = make_agent_node(_spec(), registry={}, settings_map={"test-agent": {"allow_uploads": False}})
    result = await disabled(_state("hi", "quick", file_manifest=manifest))
    assert result["_file_tools_enabled"] is False
    assert "policy.pdf" not in captured["invocations"][-1][0].content
    assert all("read_file_section" not in tools for tools in captured["bound_tools"])


async def test_output_truncation_is_explicit_instead_of_appearing_complete(captured, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(_FakeChat, "ainvoke", AsyncMock(return_value=AIMessage(
        content="Incomplete report", response_metadata={"finish_reason": "length"},
    )))
    result = await _run(captured, "hi", mode="quick")
    assert "Partial answer" in result["response_text"]
    assert "output limit" in result["response_text"]


@pytest.mark.parametrize("uploads_allowed", [True, False])
async def test_research_file_scope_uses_clean_request_and_preserves_upload_policy(captured, monkeypatch, uploads_allowed):
    from app.domains.agents.specialties import deep_research

    calls = []

    async def fake_research(**kwargs):
        calls.append(kwargs)
        yield {"type": "report", "content": "report"}

    monkeypatch.setattr(deep_research, "run_deep_research", fake_research)
    node = make_agent_node(_spec(), registry={}, agent_type="deep_research", settings_map={
        "test-agent": {"allow_uploads": uploads_allowed},
    })
    manifest = [{"id": str(uuid.uuid4()), "filename": "source.pdf"}]
    await node(_state("old reference data", "quick", user_request="Compare findings", file_manifest=manifest))
    assert calls[0]["user_message"] == "Compare findings"
    assert bool(calls[0]["config"].file_scope) is uploads_allowed


@pytest.mark.parametrize('exhausted', ['rounds', 'operations'])
async def test_coding_reserves_a_tool_free_delivery_pass(monkeypatch, captured, exhausted):
    from unittest.mock import AsyncMock
    from app.core.config import settings
    from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context
    from app.domains.agents.specialties import coding
    monkeypatch.setattr(coding, 'coding_context', AsyncMock(return_value='Authorized test workspace.'))
    monkeypatch.setattr(settings, 'coding_max_rounds', 120)
    original = _FakeChat.ainvoke
    async def invoke(self, messages, **kwargs):
        captured['delivery_bound'] = getattr(self, '_bound', False)
        return await original(self, messages, **kwargs)
    def bind(self, tools, **kwargs):
        bound = _FakeChat(captured)
        bound._bound = True
        return bound
    monkeypatch.setattr(_FakeChat, 'bind_tools', bind)
    monkeypatch.setattr(_FakeChat, 'ainvoke', invoke)
    ctx = ExecutionContext()
    ctx.budget.limits['coding_operations'] = 1
    ctx.budget.used['coding_operations'] = 1 if exhausted == 'operations' else 0
    token = set_execution_context(ctx)
    try:
        node = make_agent_node(replace(_spec(), tools=['coding_workspace']), registry={}, agent_type='coding', settings_map={
            'test-agent': {'tool_definitions': {'coding_workspace': {'description': 's' * WINDOW * 2}}},
        })
        result = await node(_state('Finish the code change', 'mid', step_count=120 if exhausted == 'rounds' else 4))
    finally:
        reset_execution_context(token)
    assert captured['delivery_bound'] is False
    assert captured['bound_tools'] == []
    assert 'Finish now without tools' in captured['invocations'][-1][-1].content
    assert result['response_text'].endswith('done')
    assert 'Incomplete' in result['response_text']


async def test_unavailable_coding_workspace_stops_before_model_call(monkeypatch, captured):
    from unittest.mock import AsyncMock
    from app.domains.agents.specialties import coding
    monkeypatch.setattr(coding, 'coding_context', AsyncMock(side_effect=coding.CodingSetupRequired('Workspace was deleted.')))
    result = await make_agent_node(_spec(), registry={}, agent_type='coding')(_state('Continue', 'mid'))
    assert result['_context_error'] == 'Workspace was deleted.'
    assert captured['invocations'] == []
    assert _route_from_agent(result) == 'turn_end'
