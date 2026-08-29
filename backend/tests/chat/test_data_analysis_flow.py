"""End-to-end: a data_analysis agent's execute_code call produces a chart,
which must show up as an SSE 'chart' event and on the persisted Message."""
from unittest.mock import AsyncMock, patch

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
from app.main import app as fastapi_app
from app.models import AgentSettings

pytestmark = pytest.mark.asyncio

FAKE_CHART = {"data": [], "layout": {"title": "Revenue"}}
FAKE_FINAL_REPLY = "Here you go: ![Revenue](chart:revenue)"


class ScriptedChatModel(BaseChatModel):
    """A minimal fake chat model that returns pre-scripted responses in
    order, bypassing GenericFakeChatModel's token-streaming reconstruction --
    that path chokes on an empty-content, tool-calls-only AIMessage (it
    yields zero chunks for the empty content, then fails to rebuild a
    ChatResult from an empty chunk stream)."""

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
async def data_analysis_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)

    # First LLM turn emits a tool call for execute_code; second turn (after
    # the tool result comes back) emits the final answer referencing the chart.
    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{
            "name": "execute_code",
            "args": {"code": "print('chart made')", "task": "Chart total revenue by month"},
            "id": "call_1",
        }],
    )
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    def fake_chat_model(model: str, temperature: float = 0.3):
        # Extra copies of final_msg as a buffer: some graph paths (mode
        # auto-selection, history summarization, etc.) may call the model
        # more times than the minimum tool-call-then-answer round trip.
        return ScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="data-analyst-test",
            name="Data Analyst",
            description="Data analysis test agent",
            system_prompt="You are a data analyst.",
            agent_type="data_analysis",
            tools=["execute_code"],
            allow_uploads=True,
            is_published=True,
        ))
        await session.commit()

    agent_registry = {
        "data-analyst-test": AgentSpec(
            slug="data-analyst-test",
            name="Data Analyst",
            description="Data analysis test agent",
            system_prompt="You are a data analyst.",
            tools=["execute_code"],
        ),
    }
    agent_settings = {
        "data-analyst-test": {"model": None, "system_prompt": None, "connected_sources": None},
    }

    runtime = AgentRuntime()
    runtime.agent_registry = agent_registry
    runtime.graph = graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings)
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_data_analysis_agent_streams_and_persists_chart_data(client, auth_headers, data_analysis_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    fake_sandbox_result = {"stdout": "chart made", "error": None, "charts": {"revenue": FAKE_CHART}}
    with patch(
        "app.domains.agents.tools_analysis.call_sandbox",
        new=AsyncMock(return_value=fake_sandbox_result),
    ):
        res = await client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "chart the revenue", "agent": "data-analyst-test"},
        )

    assert res.status_code == 200
    body = res.text
    assert "event: chart" in body
    assert "revenue" in body
    assert '"step": "tool_call"' in body
    assert "Chart total revenue by month" in body

    messages_res = await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    messages = messages_res.json()["messages"]
    assistant_messages = [m for m in messages if m["role"] == "assistant"]
    assert assistant_messages, "expected at least one assistant message"
    assert assistant_messages[-1]["chart_data"] == {"revenue": FAKE_CHART}
