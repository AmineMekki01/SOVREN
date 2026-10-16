"""Routing owns task continuity; supervisor delegation remains turn-local."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.domains.agents.graph import builder
from app.domains.agents.runtime.registry import AgentSpec

pytestmark = pytest.mark.asyncio


@pytest.fixture
def registry():
    return {
        "chat": AgentSpec(slug="chat", name="Chat", description="General", is_router=True, is_orchestrator=True),
        "hr": AgentSpec(slug="hr", name="HR", description="People, travel policy and benefits"),
        "finance": AgentSpec(slug="finance", name="Finance", description="Invoices and budgets"),
    }


def state(**overrides):
    return {
        "messages": [
            HumanMessage(content="What is the company policy about travel?"),
            AIMessage(content="Which company do you mean?"),
            HumanMessage(content="nah i mean tbibi app"),
        ],
        "current_agent": "chat",
        "orchestrator_agent": "chat",
        "routing_agent": "hr",
        "routing_entry_agent": "chat",
        "orchestrator_history": [],
        **overrides,
    }


@pytest.mark.parametrize("correction", ["nah i mean tbibi app", "non je parle de Tbibi App"])
async def test_correction_routes_with_previous_owner_and_conversation(monkeypatch, registry, correction):
    route = AsyncMock(return_value="hr")
    monkeypatch.setattr(builder, "_llm_route", route)
    messages = state()["messages"][:-1] + [HumanMessage(content=correction)]
    result = await builder.make_router_node(registry, {}, {"chat"})(state(messages=messages))
    assert route.call_args.args[:2] == (correction, "hr")
    context = json.loads(route.call_args.kwargs["conversation_context"])
    assert context[0]["content"] == "What is the company policy about travel?"
    assert context[-1]["content"] == "Which company do you mean?"
    assert result == {"current_agent": "hr", "routing_agent": "hr", "routing_entry_agent": "chat"}


async def test_clear_topic_change_can_switch_specialists(monkeypatch, registry):
    route = AsyncMock(return_value="finance")
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        messages=state()["messages"][:-1] + [HumanMessage(content="New topic: reconcile these invoices")],
    ))
    assert route.call_args.args[1] == "hr"
    assert result["routing_agent"] == result["current_agent"] == "finance"


@pytest.mark.parametrize("reply", ["thanks!", "OK", "merci", "oui", "no"])
async def test_plain_acknowledgement_keeps_owner_without_model_call(monkeypatch, registry, reply):
    route = AsyncMock()
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        messages=state()["messages"][:-1] + [HumanMessage(content=reply)],
    ))
    assert result["current_agent"] == "hr"
    route.assert_not_awaited()


async def test_acknowledgement_with_new_request_is_classified(monkeypatch, registry):
    route = AsyncMock(return_value="finance")
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        messages=state()["messages"][:-1] + [HumanMessage(content="Thanks, now reconcile my invoices")],
    ))
    route.assert_awaited_once()
    assert result["current_agent"] == "finance"


async def test_explicit_mention_overrides_task_owner_without_model_call(monkeypatch, registry):
    route = AsyncMock()
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        messages=[HumanMessage(content="@finance can you help?")],
    ))
    assert result["routing_agent"] == result["current_agent"] == "finance"
    route.assert_not_awaited()


async def test_revoked_specialist_access_is_not_reused(monkeypatch, registry):
    route = AsyncMock(return_value="hr")  # Invalid classifier output must also be rejected.
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        user_allowed_slugs=["chat", "finance"],
    ))
    assert route.call_args.args[1] == "chat"
    assert set(route.call_args.args[2]) == {"chat", "finance"}
    assert result["current_agent"] == "chat"


async def test_custom_router_does_not_reuse_owner_outside_its_routes(monkeypatch, registry):
    registry["coordinator"] = AgentSpec(slug="coordinator", name="Coordinator", description="", is_router=True)
    route = AsyncMock(return_value="finance")
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {"coordinator": ["finance"]}, {"coordinator"})(state(
        current_agent="coordinator", orchestrator_agent="coordinator", routing_entry_agent="coordinator",
    ))
    assert route.call_args.args[1] == "coordinator"
    assert set(route.call_args.args[2]) == {"coordinator", "finance"}
    assert result["routing_entry_agent"] == "coordinator"


async def test_changed_entry_does_not_inherit_another_routers_owner(monkeypatch, registry):
    route = AsyncMock(return_value="chat")
    monkeypatch.setattr(builder, "_llm_route", route)
    await builder.make_router_node(registry, {}, {"chat"})(state(routing_entry_agent="another-router"))
    assert route.call_args.args[1] == "chat"


async def test_direct_specialist_remains_fixed(monkeypatch, registry):
    route = AsyncMock()
    delegate = AsyncMock()
    monkeypatch.setattr(builder, "_llm_route", route)
    monkeypatch.setattr(builder, "_orchestrator_delegate", delegate)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        current_agent="hr", orchestrator_agent="hr",
        messages=[HumanMessage(content="What about invoices?")],
    ))
    assert result["current_agent"] == "hr"
    route.assert_not_awaited()
    delegate.assert_not_awaited()


@pytest.mark.parametrize("decision", ["finance", "SYNTHESIZE"])
async def test_supervisor_return_uses_existing_delegation_flow(monkeypatch, registry, decision):
    route = AsyncMock()
    delegate = AsyncMock(return_value=decision)
    monkeypatch.setattr(builder, "_llm_route", route)
    monkeypatch.setattr(builder, "_orchestrator_delegate", delegate)
    history = [{"agent": "hr", "output": "HR findings"}]
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        current_agent="hr", orchestrator_history=history,
    ))
    assert result["current_agent"] == ("chat" if decision == "SYNTHESIZE" else "finance")
    # Supervisory execution never replaces the initial routing owner.
    assert "routing_agent" not in result
    assert delegate.call_args.args[3] == history
    route.assert_not_awaited()


async def test_completed_delegation_limit_synthesizes_without_another_delegation(monkeypatch, registry):
    delegate = AsyncMock()
    monkeypatch.setattr(builder, "_orchestrator_delegate", delegate)
    history = [{"agent": "hr", "output": f"Completed result {index}"} for index in range(3)]
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        current_agent="hr", orchestrator_history=history,
    ))
    assert result["current_agent"] == "chat"
    assert "routing_agent" not in result
    delegate.assert_not_awaited()


async def test_supervisor_records_only_the_returned_final_child_result(monkeypatch, registry):
    delegate = AsyncMock(return_value="SYNTHESIZE")
    monkeypatch.setattr(builder, "_orchestrator_delegate", delegate)
    result = await builder.make_router_node(registry, {}, {"chat"})(state(
        current_agent="hr", response_text="Verified final findings",
        _orchestrator_result_pending=True,
    ))
    handoff = result["orchestrator_history"][0]
    assert handoff["agent"] == "hr" and handoff["output"] == "Verified final findings"
    assert handoff["task"] == "nah i mean tbibi app"
    assert handoff["available_source_references"] == []
    assert handoff["available_result_ids"] == []
    assert handoff["available_chart_ids"] == []
    assert result["_orchestrator_result_pending"] is False
    assert delegate.call_args.args[3] == result["orchestrator_history"]


async def test_routing_context_is_bounded_and_excludes_tools_system_and_latest_message():
    messages = [SystemMessage(content="private system prompt")]
    for index in range(12):
        messages.extend([
            HumanMessage(content=f"question {index} " + "x" * 2000),
            ToolMessage(content="raw tool secret", tool_call_id=f"tool-{index}"),
            AIMessage(content="internal search planning", tool_calls=[
                {"name": "retrieve", "args": {"query": "private"}, "id": f"call-{index}"},
            ]),
            AIMessage(content=""),
            AIMessage(content=f"answer {index}"),
        ])
    messages.append(HumanMessage(content="LATEST CORRECTION"))
    context = builder._routing_conversation_context(messages)
    recent = json.loads(context)
    assert len(recent) == 6
    assert all(len(message["content"]) <= 800 for message in recent)
    assert recent[0]["content"].startswith("question 9")
    assert recent[-1]["content"] == "answer 11"
    assert all(text not in context for text in [
        "private system prompt", "raw tool secret", "internal search planning", "LATEST CORRECTION",
    ])


async def test_classifier_receives_context_as_data_and_falls_back_to_owner(monkeypatch, registry):
    llm = SimpleNamespace(ainvoke=AsyncMock(return_value=AIMessage(content="unknown-agent")))
    monkeypatch.setattr(builder, "get_chat_model", Mock(return_value=llm))
    monkeypatch.setattr(builder, "resolve_internal_model", AsyncMock(return_value="gpt-5.6-luna"))
    monkeypatch.setattr(builder, "record_usage_from_context", Mock())
    context = builder._routing_conversation_context(state()["messages"])
    result = await builder._llm_route("nah i mean tbibi app", "hr", registry, conversation_context=context)
    messages = llm.ainvoke.call_args.args[0]
    data = json.loads(messages[1].content)
    assert data["current_agent"] == "hr"
    assert data["user"] == "nah i mean tbibi app"
    assert "travel" in data["recent_conversation"]
    assert "nah i mean tbibi app" not in messages[0].content
    assert result == "hr"
