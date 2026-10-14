"""Review policies preserve memory and apply after tools and reflection."""

from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from pydantic import ValidationError

from app.domains.agents.graph import builder, memory_nodes
from app.domains.agents.graph.context import resolve_effective_mode
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.schemas.settings import AgentDraftSave, AgentSettingCreate, AgentSettingUpdate


@pytest.mark.parametrize("schema", [AgentSettingCreate, AgentSettingUpdate, AgentDraftSave])
def test_verification_policy_rejects_unknown_values(schema):
    kwargs = {"slug": "test"} if schema is AgentSettingCreate else {}
    assert schema(**kwargs).memory_verification_policy == "always"
    with pytest.raises(ValidationError):
        schema(**kwargs, memory_verification_policy="disable_everything")


@pytest.mark.parametrize(("policy", "mode", "checks"), [
    ("always", "quick", True), ("always", "mid", True), ("always", "deep", True),
    ("skip_quick", "quick", False), ("skip_quick", "auto", False),
    ("skip_quick", "mid", True), ("skip_quick", "deep", True),
    ("deep_only", "quick", False), ("deep_only", "mid", False), ("deep_only", "deep", True),
])
@pytest.mark.parametrize("uses_tools", [False, True])
async def test_graph_applies_policy_and_retains_memory(monkeypatch, policy, mode, checks, uses_tools):
    calls = []
    recall = AsyncMock(return_value={"memory_context": "Name: Sam", "memory_pipeline_enabled": True})
    store = AsyncMock(return_value={})
    review = AsyncMock(return_value=(False, ""))
    reflect = AsyncMock(return_value={"reflection_done": True, "_needs_rethink": False})

    async def agent(state):
        calls.append(state["memory_context"])
        if uses_tools and len(calls) == 1:
            response = AIMessage(content="", tool_calls=[{"name": "retrieve", "args": {}, "id": "tool-1"}])
        else:
            response = AIMessage(content="Hi Sam!")
        return {"messages": [response], "response_text": response.content,
                "effective_mode": resolve_effective_mode(state["mode"], "Hello"), "step_count": len(calls)}

    tools = AsyncMock(return_value={"messages": [ToolMessage(content="Policy", tool_call_id="tool-1")]})
    monkeypatch.setattr(builder, "make_agent_node", lambda *a, **kw: agent)
    monkeypatch.setattr(builder, "make_memory_pre_node", lambda *a, **kw: recall)
    monkeypatch.setattr(builder, "make_memory_post_node", lambda *a, **kw: store)
    monkeypatch.setattr(builder, "make_tools_node", lambda *a, **kw: tools)
    monkeypatch.setattr(builder, "make_reflect_node", lambda: reflect)
    monkeypatch.setattr(memory_nodes, "_check_response_consistency", review)
    graph = builder.build_graph(
        MemorySaver(), agent_registry={"test": AgentSpec(slug="test", name="Test", description="Test", tools=[])},
        agent_settings={"test": {"memory_enabled": True, "memory_verification_policy": policy}},
    )
    result = await graph.ainvoke({
        "messages": [HumanMessage(content="Hello")], "current_agent": "test",
        "forced_agent": "test", "orchestrator_agent": "test", "mode": mode,
    }, {"configurable": {"thread_id": "verification-test"}})
    recall.assert_awaited_once()
    store.assert_awaited_once()
    assert all(context == "Name: Sam" for context in calls)
    assert review.await_count == int(checks)
    assert reflect.await_count == int(mode == "deep")
    assert tools.await_count == int(uses_tools)
    assert result["response_text"] == "Hi Sam!"


async def test_deep_memory_conflict_revises_only_once_after_reflection(monkeypatch):
    replies = ["Hi Alex!", "Hi Sam!"]
    review = AsyncMock(return_value=(True, "wrong name"))
    reflect = AsyncMock(return_value={"reflection_done": True, "_needs_rethink": False})
    store = AsyncMock(return_value={})

    async def agent(state):
        response = AIMessage(content=replies.pop(0))
        return {"messages": [response], "response_text": response.content, "effective_mode": "deep"}

    monkeypatch.setattr(builder, "make_agent_node", lambda *a, **kw: agent)
    monkeypatch.setattr(builder, "make_memory_pre_node", lambda *a, **kw: AsyncMock(return_value={"memory_context": "Name: Sam"}))
    monkeypatch.setattr(builder, "make_memory_post_node", lambda *a, **kw: store)
    monkeypatch.setattr(builder, "make_reflect_node", lambda: reflect)
    monkeypatch.setattr(memory_nodes, "_check_response_consistency", review)
    graph = builder.build_graph(
        MemorySaver(), agent_registry={"test": AgentSpec(slug="test", name="Test", description="Test", tools=[])},
        agent_settings={"test": {"memory_enabled": True}},
    )
    result = await graph.ainvoke({
        "messages": [HumanMessage(content="Hello")], "current_agent": "test",
        "forced_agent": "test", "orchestrator_agent": "test", "mode": "deep",
    }, {"configurable": {"thread_id": "revision-test"}})
    assert result["response_text"] == "Hi Sam!"
    assert result["_memory_revised"] is True
    assert not replies
    review.assert_awaited_once()
    reflect.assert_awaited_once()
    store.assert_awaited_once()


async def test_unrecognized_legacy_policy_preserves_verification(monkeypatch):
    review = AsyncMock(return_value=(False, ""))
    monkeypatch.setattr(memory_nodes, "_check_response_consistency", review)
    node = memory_nodes.make_memory_check_node("test", verification_policy="unknown")
    await node({"messages": [HumanMessage(content="Hi"), AIMessage(content="Hello")],
                "memory_context": "Name: Sam", "effective_mode": "quick"})
    review.assert_awaited_once()
