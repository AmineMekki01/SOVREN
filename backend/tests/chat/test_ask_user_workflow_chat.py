"""End-to-end: a workflow with an ask_user node pauses mid-chat-turn, shows
a durable pending_question card, and resumes to a real agent reply once
answered -- see docs/superpowers/specs/2026-08-10-ask-user-workflow-node-design.md.
"""
from pydantic import PrivateAttr

import pytest

from tests.conftest import seed_runtime
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents.graph import builder as graph_module
from app.core.execution_context import current_context
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings, AgentWorkflow
from app.domains.agents.workflows import engine as workflows_module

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
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    # graph.py's _create_pending_question_records/_persist_workflow_run_result
    # import async_session_factory locally inside the function body (this
    # module's own established pattern), so patching graph_module's own
    # attribute wouldn't affect them -- patch the real source instead.
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{"name": "run_shipping", "args": {}, "id": "call_1"}],
    )
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    def fake_chat_model(model: str, temperature: float = 0.3):
        # A correctly-behaving pause turn stops right after the tool call --
        # only the resume call consumes a further scripted response.
        return ScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(workflows_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        # A second, differently-slugged agent registered *before* the HR test
        # agent -- if resume code wrongly falls back to registry_keys[0]
        # instead of the paused message's real owner, this decoy is what it
        # would land on, making that regression visible instead of silently
        # matching by coincidence (a single-agent registry can't tell the two
        # apart, since registry_keys[0] would equal the correct agent anyway).
        session.add(AgentSettings(slug="chat-decoy", name="Chat", agent_type="standard", is_published=True))
        session.add(AgentSettings(slug="hr-ask-user-test", name="HR", agent_type="standard", is_published=True))
        session.add(AgentWorkflow(
            slug="shipping", name="Shipping",
            trigger_description="Use this to arrange shipping.",
            enabled=True, is_published=True, definition=WORKFLOW_DEFINITION,
            assigned_agent_slugs=["hr-ask-user-test"],
        ))
        await session.commit()

    agent_registry = {
        "chat-decoy": AgentSpec(
            slug="chat-decoy", name="Chat", description="Decoy default agent",
            system_prompt="You are Chat.", tools=[],
        ),
        "hr-ask-user-test": AgentSpec(
            slug="hr-ask-user-test", name="HR", description="HR test agent",
            system_prompt="You are HR.", tools=[],
        ),
    }
    agent_settings = {
        "chat-decoy": {"model": None, "system_prompt": None, "connected_sources": None},
        "hr-ask-user-test": {"model": None, "system_prompt": None, "connected_sources": None},
    }
    workflows = {"hr-ask-user-test": [{
        "slug": "shipping", "name": "Shipping",
        "trigger_description": "Use this to arrange shipping.", "description": "",
        "definition": WORKFLOW_DEFINITION,
    }]}

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(
        MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings, workflows=workflows,
    ))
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


async def test_pausing_finds_this_tenant_workflow_not_a_same_named_decoy_from_another_tenant(
    client, auth_headers, ask_user_chat_env, session_factory,
):
    """Regression: workflow slugs are only unique per (tenant_id, slug) --
    a same-named workflow row belonging to a different tenant must never be
    the one a paused run gets stamped with.
    """
    import uuid

    from sqlalchemy import select

    from app.models import WorkflowPausedRun

    other_tenant_id = uuid.uuid4()
    async with session_factory() as session:
        # Delete and re-insert the fixture's real "shipping" row *after* the
        # decoy, so an unscoped, unordered query (the pre-fix behavior) would
        # deterministically hit the decoy first on SQLite's rowid-ordered
        # full table scan -- inserting the decoy second wouldn't actually
        # exercise the collision, since the real row already has the lower
        # rowid from the fixture's own setup.
        real_workflow_before = await session.scalar(
            select(AgentWorkflow).where(AgentWorkflow.slug == "shipping")
        )
        await session.delete(real_workflow_before)
        await session.flush()

        session.add(AgentWorkflow(
            tenant_id=other_tenant_id,
            slug="shipping", name="Shipping (other tenant's decoy)",
            trigger_description="Use this to arrange shipping.",
            enabled=True, is_published=True, definition=WORKFLOW_DEFINITION,
        ))
        await session.flush()

        session.add(AgentWorkflow(
            slug="shipping", name="Shipping",
            trigger_description="Use this to arrange shipping.",
            enabled=True, is_published=True, definition=WORKFLOW_DEFINITION,
            assigned_agent_slugs=["hr-ask-user-test"],
        ))
        await session.commit()

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test"},
    )
    assert res.status_code == 200

    async with session_factory() as session:
        real_workflow = await session.scalar(
            select(AgentWorkflow).where(
                AgentWorkflow.slug == "shipping",
                AgentWorkflow.tenant_id != other_tenant_id,
            )
        )
        paused = await session.scalar(
            select(WorkflowPausedRun).where(WorkflowPausedRun.conversation_id == uuid.UUID(convo["id"]))
        )
        assert paused is not None
        assert paused.agent_workflow_id == real_workflow.id

    # And resuming with the answer must actually work, not 500 -- proving the
    # paused-run row points at a workflow this tenant can actually load.
    answer_res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert answer_res.status_code == 200


async def test_ask_user_pause_stops_the_turn_without_a_spurious_extra_reply(client, auth_headers, ask_user_chat_env):
    """Regression: once the tool call pauses on ask_office, the graph must
    stop the turn immediately -- it must not loop back into the agent node
    and let it free-improvise a second reply (the scripted waiting_reply_msg)
    about a pause it has no real understanding of."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test"},
    )
    assert res.status_code == 200
    assert FAKE_WAITING_REPLY not in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant_messages = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert len(assistant_messages) == 1


async def test_resume_after_answer_keeps_the_original_forced_agent(client, auth_headers, ask_user_chat_env):
    """Regression: when the user explicitly picks a non-router agent (the
    frontend sends force_agent=True for that), conversation.entry_agent is
    never persisted -- chat.py's entry_agent-save guard explicitly skips it
    for forced turns. So the workflow-resume code must not rely on that
    column to figure out which agent owns the paused question; it must come
    from the paused message's own agent_id instead."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-ask-user-test", "force_agent": True},
    )
    assert res.status_code == 200

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    pending_messages = [m for m in detail["messages"] if m.get("pending_question")]
    assert len(pending_messages) == 1
    assert pending_messages[0]["agent_id"] == "hr-ask-user-test"

    res2 = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert res2.status_code == 200

    detail2 = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant_messages = [m for m in detail2["messages"] if m["role"] == "assistant"]
    final = next(m for m in assistant_messages if FAKE_FINAL_REPLY in m["content"])
    assert final["agent_id"] == "hr-ask-user-test"


async def test_answer_endpoint_sets_execution_context_for_the_resume_call(client, auth_headers, ask_user_chat_env, monkeypatch):
    """Regression: nested LLM calls a workflow makes while resuming (RAG
    query expansion, summarize steps, agent-type steps) attribute their cost
    via the execution context -- the resume endpoint must set that
    context around resume_workflow_run(), the same way the tools node does
    for a fresh workflow call, or resumed workflows are a free lunch."""
    captured_context = {}
    real_resume = workflows_module.resume_workflow_run

    async def spying_resume(*args, **kwargs):
        ctx = current_context()
        if ctx is not None:
            captured_context.update({
                "agent_slug": ctx.agent_slug,
                "conversation_id": ctx.conversation_id,
            })
        return await real_resume(*args, **kwargs)

    monkeypatch.setattr(workflows_module, "resume_workflow_run", spying_resume)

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
    assert captured_context["agent_slug"] == "hr-ask-user-test"
    assert str(captured_context["conversation_id"]) == convo["id"]
    assert current_context() is None


async def test_completed_resume_does_not_resurface_the_original_pending_question(client, auth_headers, ask_user_chat_env):
    """Regression: pending_new_question must not leak across turns via the
    LangGraph checkpoint. Once the workflow fully resolves (no new pause),
    the resume turn's own `done` event must not resend the original,
    already-answered pending_question as if it were new -- that produces a
    duplicate, still-clickable card on the frontend for a question that has
    already been answered."""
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
    assert "new_pending_question" not in res.text


async def test_answer_endpoint_404s_when_nothing_is_pending(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert res.status_code == 404


async def test_answer_endpoint_rejects_an_answer_over_8000_chars(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "a" * 8001},
    )
    assert res.status_code == 422


async def test_answer_endpoint_rejects_an_empty_answer(client, auth_headers, ask_user_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": ""},
    )
    assert res.status_code == 422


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


TWO_QUESTION_WORKFLOW_DEFINITION = {
    "nodes": [
        {"id": "input", "type": "input", "input_config": {"fields": []}},
        {
            "id": "ask_office", "type": "ask_user", "output_var": "output",
            "ask_user_config": {
                "question": "Which office should we ship to?", "answer_type": "options",
                "options": ["Paris", "Berlin"],
            },
        },
        {
            "id": "ask_notes", "type": "ask_user", "output_var": "output",
            "ask_user_config": {"question": "Any special delivery notes?", "answer_type": "text", "options": None},
        },
        {"id": "output", "type": "output", "output_config": {"source": "ask_notes.output"}},
    ],
    "edges": [
        {"id": "e1", "source": "input", "target": "ask_office"},
        {"id": "e2", "source": "ask_office", "target": "ask_notes"},
        {"id": "e3", "source": "ask_notes", "target": "output"},
    ],
}


@pytest.fixture
async def two_question_chat_env(monkeypatch, session_factory):
    """Like ask_user_chat_env, but with two sequential ask_user nodes -- for
    testing that the final completion turn restates *both* Q&A pairs. Also
    captures every list of messages the model was called with, so a test can
    inspect exactly what context the model saw on the completion turn."""
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{"name": "run_shipping2", "args": {}, "id": "call_1"}],
    )
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    seen_calls: list[list] = []

    class CapturingScriptedChatModel(ScriptedChatModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            seen_calls.append(list(messages))
            return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return CapturingScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(workflows_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(slug="hr-two-q-test", name="HR", agent_type="standard", is_published=True))
        session.add(AgentWorkflow(
            slug="shipping2", name="Shipping2",
            trigger_description="Use this to arrange shipping.",
            enabled=True, is_published=True, definition=TWO_QUESTION_WORKFLOW_DEFINITION,
            assigned_agent_slugs=["hr-two-q-test"],
        ))
        await session.commit()

    agent_registry = {
        "hr-two-q-test": AgentSpec(
            slug="hr-two-q-test", name="HR", description="HR test agent",
            system_prompt="You are HR.", tools=[],
        ),
    }
    agent_settings = {"hr-two-q-test": {"model": None, "system_prompt": None, "connected_sources": None}}
    workflows = {"hr-two-q-test": [{
        "slug": "shipping2", "name": "Shipping2",
        "trigger_description": "Use this to arrange shipping.", "description": "",
        "definition": TWO_QUESTION_WORKFLOW_DEFINITION,
    }]}

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(
        MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings, workflows=workflows,
    ))
    fastapi_app.state.runtime = runtime
    yield seen_calls
    fastapi_app.state.runtime = None


async def test_workflow_completion_system_note_restates_all_qa_pairs(client, auth_headers, two_question_chat_env):
    """Regression: once a multi-question workflow finally completes, the
    model must be given every question and answer explicitly -- not just a
    terse [System note: ... finished. Result: X] with no memory of what X
    means, since intermediate pause/answer cycles never touch the graph's
    own conversation history."""
    seen_calls = two_question_chat_env
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please arrange shipping", "agent": "hr-two-q-test"},
    )

    res1 = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer", headers=auth_headers, json={"answer": "Paris"},
    )
    assert res1.status_code == 200

    res2 = await client.post(
        f"/api/chat/{convo['id']}/pending-question/answer",
        headers=auth_headers, json={"answer": "Fragile, handle with care"},
    )
    assert res2.status_code == 200

    assert seen_calls, "the model was never called on the completion turn"
    system_note = next(
        m for call in seen_calls for m in call
        if getattr(m, "type", None) == "human" and "System note" in getattr(m, "content", "")
    )
    assert "Which office should we ship to?" in system_note.content
    assert "Paris" in system_note.content
    assert "Any special delivery notes?" in system_note.content
    assert "Fragile, handle with care" in system_note.content
