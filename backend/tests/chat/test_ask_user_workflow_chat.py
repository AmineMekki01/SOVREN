"""End-to-end: a workflow with an ask_user node pauses mid-chat-turn, shows
a durable pending_question card, and resumes to a real agent reply once
answered -- see docs/superpowers/specs/2026-08-10-ask-user-workflow-node-design.md.
"""
from pydantic import PrivateAttr

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents import graph as graph_module
from app.domains.agents import llm as llm_module
from app.domains.agents.registry import AgentSpec
from app.domains.agents.runtime import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings, AgentWorkflow

pytestmark = pytest.mark.asyncio

FAKE_WAITING_REPLY = "Sure, let me know the office and I'll continue."
FAKE_FINAL_REPLY = "Done -- shipping arranged for the Paris office."

WORKFLOW_DEFINITION = {
    "nodes": [
        {"id": "input", "type": "input", "input_config": {"fields": []}},
        {
            "id": "ask_office", "type": "ask_user", "output_var": "output",
            "ask_user_config": {
                "question": "Which office should we ship to?", "answer_type": "options",
                "options": ["Paris", "Berlin"],
            },
        },
        {"id": "output", "type": "output", "output_config": {"source": "ask_office.output"}},
    ],
    "edges": [{"id": "e1", "source": "input", "target": "ask_office"}, {"id": "e2", "source": "ask_office", "target": "output"}],
}


class ScriptedChatModel(BaseChatModel):
    """A minimal fake chat model that returns pre-scripted responses in
    order -- see test_workflow_trace_in_chat.py's ScriptedChatModel for the
    same pattern."""

    responses: list

    _call_count: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _next_message(self) -> AIMessage:
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        return self.responses[idx]

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])


@pytest.fixture
async def ask_user_chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "async_session_factory", session_factory)
    # graph.py's _create_pending_question_records/_persist_workflow_run_result
    # import async_session_factory locally inside the function body (this
    # module's own established pattern), so patching graph_module's own
    # attribute wouldn't affect them -- patch the real source instead.
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{"name": "run_shipping", "args": {}, "id": "call_1"}],
    )
    waiting_reply_msg = AIMessage(content=FAKE_WAITING_REPLY)
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return ScriptedChatModel(responses=[tool_call_msg, waiting_reply_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(slug="hr-ask-user-test", name="HR", agent_type="standard", is_published=True))
        session.add(AgentWorkflow(
            owner_agent_slug="hr-ask-user-test", slug="shipping", name="Shipping",
            trigger_description="Use this to arrange shipping.",
            enabled=True, is_published=True, definition=WORKFLOW_DEFINITION,
        ))
        await session.commit()

    agent_registry = {
        "hr-ask-user-test": AgentSpec(
            slug="hr-ask-user-test", name="HR", description="HR test agent",
            system_prompt="You are HR.", tools=[],
        ),
    }
    agent_settings = {"hr-ask-user-test": {"model": None, "system_prompt": None, "connected_sources": None}}
    workflows = {"hr-ask-user-test": [{
        "slug": "shipping", "name": "Shipping",
        "trigger_description": "Use this to arrange shipping.", "description": "",
        "definition": WORKFLOW_DEFINITION,
    }]}

    runtime = AgentRuntime()
    runtime.agent_registry = agent_registry
    runtime.graph = graph_module.build_graph(
        MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings, workflows=workflows,
    )
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_ask_user_node_pauses_the_turn_and_shows_a_pending_question(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test"},
    )
    assert res.status_code == 200

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    pending_messages = [m for m in detail["messages"] if m.get("pending_question")]
    assert len(pending_messages) == 1
    pq = pending_messages[0]["pending_question"]
    assert pq["question"] == "Which office should we ship to?"
    assert pq["answer_type"] == "options"
    assert pq["options"] == ["Paris", "Berlin"]
    assert pq["answer"] is None


async def test_answer_endpoint_404s_when_nothing_is_pending(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert res.status_code == 404


async def test_answer_endpoint_rejects_an_answer_not_in_options(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test"},
    )

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Tokyo"},
    )
    assert res.status_code == 422


async def test_answering_writes_the_answer_in_place_and_resumes_to_a_real_reply(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test"},
    )

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert res.status_code == 200
    assert FAKE_FINAL_REPLY in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    pending_messages = [m for m in detail["messages"] if m.get("pending_question")]
    assert len(pending_messages) == 1
    pq = pending_messages[0]["pending_question"]
    # The question text is untouched -- the answer is added alongside it,
    # never replacing it.
    assert pq["question"] == "Which office should we ship to?"
    assert pq["answer"] == "Paris"
    assert pq["answered_at"] is not None

    assistant_messages = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert any(FAKE_FINAL_REPLY in m["content"] for m in assistant_messages)
