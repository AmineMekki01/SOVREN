"""Exercise routing ownership across persisted SSE turns and supervisor synthesis."""
import json
from itertools import cycle
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.language_models.base import BaseLanguageModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents.graph import builder
from app.domains.agents.runtime import llm
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.chat.routers import chat
from app.main import app
from app.models import AgentSettings
from tests.conftest import seed_runtime

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def routing_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat, "tenant_scoped_session", session_factory)
    monkeypatch.setattr(chat, "start_title_generation", lambda *args: None)
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))
    monkeypatch.setattr(GenericFakeChatModel, "bind_tools", lambda self, tools, **kwargs: self)

    def model(*args, **kwargs):
        return GenericFakeChatModel(messages=cycle([AIMessage(content="Specialist findings.")]))

    monkeypatch.setattr(builder, "get_chat_model", model)
    monkeypatch.setattr(llm, "get_chat_model", model)

    async def classify(message, current_agent, registry, **kwargs):
        if "invoices" in message:
            return "finance"
        if "travel policy" in message:
            return "hr"
        return current_agent

    route = AsyncMock(side_effect=classify)
    delegate = AsyncMock(return_value="SYNTHESIZE")
    monkeypatch.setattr(builder, "_llm_route", route)
    monkeypatch.setattr(builder, "_orchestrator_delegate", delegate)
    registry = {
        "chat": AgentSpec(slug="chat", name="Chat", description="General", is_router=True, is_orchestrator=True),
        "hr": AgentSpec(slug="hr", name="HR", description="HR"),
        "finance": AgentSpec(slug="finance", name="Finance", description="Finance"),
    }
    async with session_factory() as session:
        for spec in registry.values():
            session.add(AgentSettings(
                slug=spec.slug, name=spec.name, description=spec.description,
                is_router=spec.is_router, is_orchestrator=spec.is_orchestrator,
                is_published=True, tools=[],
            ))
        await session.commit()
    graph = builder.build_graph(MemorySaver(), agent_registry=registry, agent_settings={})
    inputs = []
    real_events = graph.astream_events

    async def capture_inputs(input_state, *args, **kwargs):
        inputs.append(input_state)
        async for event in real_events(input_state, *args, **kwargs):
            yield event

    monkeypatch.setattr(graph, "astream_events", capture_inputs)
    runtime = AgentRuntime()
    seed_runtime(runtime, registry, graph)
    app.state.runtime = runtime
    yield SimpleNamespace(graph=graph, route=route, delegate=delegate, inputs=inputs)
    app.state.runtime = None


async def send(client, headers, conversation_id, content, **kwargs):
    response = await client.post(
        f"/api/chat/{conversation_id}/stream", headers=headers,
        json={"content": content, "agent": "chat", "mode": "quick", **kwargs},
    )
    assert response.status_code == 200
    assert "event: done" in response.text
    assert "event: error" not in response.text, response.text
    return response


async def checkpoint(env, conversation_id):
    return (await env.graph.aget_state({"configurable": {"thread_id": conversation_id}})).values


async def test_correction_keeps_hr_after_supervisor_synthesis_then_topic_change_routes_finance(
    client, auth_headers, routing_env,
):
    conversation = (await client.post("/api/conversations", headers=auth_headers)).json()
    cid = conversation["id"]
    for message, expected_owner in [
        ("What is the company travel policy?", "hr"),
        ("nah i mean tbibi app", "hr"),
        ("thanks!", "hr"),
        ("New topic: reconcile these invoices", "finance"),
    ]:
        await send(client, auth_headers, cid, message)
        values = await checkpoint(routing_env, cid)
        assert values["routing_agent"] == expected_owner
        assert values["current_agent"] == "chat"  # Supervisor synthesis still runs.
        assert len(values["orchestrator_history"]) == 1  # No previous turn's delegations.
    assert [call.args[1] for call in routing_env.route.await_args_list] == ["chat", "hr", "hr"]
    correction_context = routing_env.route.await_args_list[1].kwargs["conversation_context"]
    assert "company travel policy" in correction_context
    assert all(input_state["orchestrator_history"] == [] for input_state in routing_env.inputs)
    assert routing_env.delegate.await_count == 4


async def test_explicit_specialist_choice_updates_owner_for_subsequent_chat_turn(
    client, auth_headers, routing_env,
):
    conversation = (await client.post("/api/conversations", headers=auth_headers)).json()
    cid = conversation["id"]
    await send(client, auth_headers, cid, "What is the travel policy?")
    await send(client, auth_headers, cid, "Help me here", agent="finance", force_agent=True)
    assert (await checkpoint(routing_env, cid))["routing_agent"] == "finance"
    await send(client, auth_headers, cid, "What about the deadline?")
    assert routing_env.route.call_args.args[1] == "finance"
    assert (await checkpoint(routing_env, cid))["routing_agent"] == "finance"


async def test_new_conversation_does_not_inherit_another_tasks_owner(client, auth_headers, routing_env):
    first = (await client.post("/api/conversations", headers=auth_headers)).json()
    await send(client, auth_headers, first["id"], "Reconcile these invoices")
    second = (await client.post("/api/conversations", headers=auth_headers)).json()
    await send(client, auth_headers, second["id"], "nah i mean tbibi app")
    assert routing_env.route.call_args.args[1] == "chat"
    assert "conversation_context" not in routing_env.route.call_args.kwargs


@pytest.mark.parametrize("action", ["edit", "regenerate"])
async def test_replay_does_not_reuse_future_owner_or_future_context(client, auth_headers, routing_env, action):
    conversation = (await client.post("/api/conversations", headers=auth_headers)).json()
    cid = conversation["id"]
    await send(client, auth_headers, cid, "What is the travel policy?")
    await send(client, auth_headers, cid, "Reconcile these invoices")
    detail = (await client.get(f"/api/conversations/{cid}", headers=auth_headers)).json()
    if action == "edit":
        response = await client.post(
            f"/api/chat/{cid}/messages/{detail['messages'][0]['id']}/edit", headers=auth_headers,
            json={"content": "nah i mean tbibi app", "mode": "quick"},
        )
    else:
        response = await client.post(
            f"/api/chat/{cid}/regenerate", headers=auth_headers, json={"mode": "quick"},
        )
    assert response.status_code == 200
    assert "event: done" in response.text
    assert "event: error" not in response.text, response.text
    assert routing_env.route.call_args.args[1] == "chat"
    if action == "edit":
        assert "conversation_context" not in routing_env.route.call_args.kwargs
    else:
        context = json.loads(routing_env.route.call_args.kwargs["conversation_context"])
        assert len(context) == 2
        assert context[0]["content"] == "What is the travel policy?"
    assert routing_env.inputs[-1]["routing_agent"] is None
