"""The SSE step stream should show which specific tool is running and its
short detail (query/ticket key), not just a generic 'searching' label -- and
which agent is thinking, not just 'thinking'."""
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver
from pydantic import PrivateAttr

from app.domains.agents import graph as graph_module
from app.domains.agents import llm as llm_module
from app.domains.agents.registry import AgentSpec
from app.domains.agents.runtime import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.domains.chat.routers.chat import _describe_tool_call
from app.main import app as fastapi_app
from app.models import AgentSettings

pytestmark = pytest.mark.asyncio


def test_describe_tool_call_extracts_search_query():
    assert _describe_tool_call("web_search", {"query": "vendor liability caps"}) == "vendor liability caps"
    assert _describe_tool_call("retrieve", {"query": "PTO policy", "sources": []}) == "PTO policy"


def test_describe_tool_call_extracts_jira_fields():
    assert _describe_tool_call("create_jira_ticket", {"summary": "Laptop broken", "description": "long body..."}) == "Laptop broken"
    assert _describe_tool_call("get_jira_ticket", {"ticket_key": "IT-42"}) == "IT-42"


def test_describe_tool_call_never_shows_code_or_unknown_tool_args():
    """execute_code's args are a full code blob -- never surface that in a
    live step label. Unknown/workflow tools have no known safe field either."""
    assert _describe_tool_call("execute_code", {"code": "import pandas as pd\n..."}) is None
    assert _describe_tool_call("some_dynamic_workflow_tool", {"anything": "value"}) is None
    assert _describe_tool_call("get_my_jira_tickets", {}) is None


def test_describe_tool_call_truncates_long_detail():
    long_query = "x" * 200
    detail = _describe_tool_call("web_search", {"query": long_query})
    assert detail is not None
    assert len(detail) <= 101
    assert detail.endswith("…")


def test_describe_tool_call_handles_missing_or_non_string_args():
    assert _describe_tool_call("web_search", {}) is None
    assert _describe_tool_call("web_search", {"query": None}) is None
    assert _describe_tool_call("web_search", "not-a-dict") is None


class _ScriptedChatModel(BaseChatModel):
    """Returns pre-scripted responses in order, ignoring bind_tools (which
    GenericFakeChatModel can't do for a tool-calls-only first turn)."""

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
async def tool_step_chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{"name": "web_search", "args": {"query": "vendor liability cap guidelines"}, "id": "call_1"}],
    )
    final_msg = AIMessage(content="Here's what I found.")

    def fake_chat_model(model: str, temperature: float = 0.3, reasoning_effort=None):
        return _ScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="step-test", name="Legal Helper", agent_type="standard", tools=["web_search"], is_published=True,
        ))
        await session.commit()

    agent_registry = {
        "step-test": AgentSpec(
            slug="step-test", name="Legal Helper", description="test agent",
            system_prompt="You are helpful.", tools=["web_search"],
        ),
    }
    agent_settings = {"step-test": {"model": None, "system_prompt": None, "connected_sources": None}}

    runtime = AgentRuntime()
    runtime.agent_registry = agent_registry
    runtime.graph = graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings)
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_tool_call_step_shows_tool_name_and_query(client, auth_headers, tool_step_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What's the standard liability cap?", "agent": "step-test"},
    )
    assert res.status_code == 200
    assert '"step": "tool_call"' in res.text
    assert '"tool": "web_search"' in res.text
    assert "vendor liability cap guidelines" in res.text


async def test_thinking_step_shows_the_agent_display_name(client, auth_headers, tool_step_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What's the standard liability cap?", "agent": "step-test"},
    )
    assert res.status_code == 200
    assert '"step": "thinking", "detail": "Legal Helper"' in res.text


async def test_one_tool_call_logs_exactly_one_completed_entry(client, auth_headers, tool_step_chat_env, session_factory):
    """Regression test: on_tool_end used to append its own 'completed' entry
    on top of the one on_chain_end already writes by matching the tools
    node's output back to the started entry by tool_call_id -- so a single
    real tool call produced two log entries."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What's the standard liability cap?", "agent": "step-test"},
    )
    assert res.status_code == 200

    import uuid

    from sqlalchemy import select

    from app.models import Message

    async with session_factory() as session:
        msg = (await session.scalars(
            select(Message).where(
                Message.conversation_id == uuid.UUID(convo["id"]),
                Message.tool_calls_log.is_not(None),
            )
        )).first()

    assert msg is not None
    completed = [e for e in msg.tool_calls_log if e.get("status") == "completed"]
    assert len(completed) == 1, f"expected exactly one completed entry, got {len(completed)}: {completed}"
