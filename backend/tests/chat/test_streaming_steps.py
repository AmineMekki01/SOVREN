"""The SSE step stream should show which specific tool is running and its
short detail (query/ticket key), not just a generic 'searching' label -- and
which agent is thinking, not just 'thinking'."""
import json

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
from app.domains.chat.routers.chat import _describe_tool_call, _step_payload_for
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
    long_query = "x" * 400
    detail = _describe_tool_call("web_search", {"query": long_query})
    assert detail is not None
    assert len(detail) <= 301
    assert detail.endswith("…")


def test_describe_tool_call_handles_missing_or_non_string_args():
    assert _describe_tool_call("web_search", {}) is None
    assert _describe_tool_call("web_search", {"query": None}) is None
    assert _describe_tool_call("web_search", "not-a-dict") is None


def test_describe_tool_call_extracts_schema_table_for_dynamic_snowflake_tools():
    """Snowflake tool names are per-connector (snowflake_<slug>_describe_table),
    so this has to match by suffix instead of an exact-name lookup."""
    assert _describe_tool_call(
        "snowflake_acme_finance_describe_table", {"schema_name": "public", "table": "invoices"}
    ) == "public.invoices"
    assert _describe_tool_call("acme-finance-db_describe_table", {"schema_name": "raw", "table": "orders"}) == "raw.orders"


def test_step_payload_for_maps_node_starts_to_their_step():
    assert _step_payload_for({"event": "on_chain_start", "name": "router"}, set(), {}) == {"step": "routing"}
    assert _step_payload_for({"event": "on_chain_start", "name": "reflect"}, set(), {}) == {"step": "verifying"}


def test_step_payload_for_names_the_thinking_agent():
    class _Spec:
        name = "Data Analyst"

    payload = _step_payload_for(
        {"event": "on_chain_start", "name": "analyst"}, {"analyst"}, {"analyst": _Spec()}
    )
    assert payload == {"step": "thinking", "detail": "Data Analyst"}


def test_step_payload_for_maps_custom_tool_call_to_tool_and_detail():
    event = {
        "event": "on_custom_event",
        "name": "tool_call",
        "data": {"tool": "web_search", "args": {"query": "vendor liability caps"}},
    }
    assert _step_payload_for(event, set(), {}) == {
        "step": "tool_call", "tool": "web_search", "detail": "vendor liability caps",
    }


def test_step_payload_for_forwards_deep_research_progress():
    event = {
        "event": "on_custom_event",
        "name": "progress",
        "data": {"step": "planning", "detail": "Creating research plan..."},
    }
    assert _step_payload_for(event, set(), {}) == {"step": "planning", "detail": "Creating research plan..."}


def test_step_payload_for_ignores_events_that_are_not_steps():
    """The tools node start carries the tool_calls_log accumulation but must
    not emit a step of its own -- the custom tool_call event does that, with
    the real tool name."""
    assert _step_payload_for({"event": "on_chain_start", "name": "tools"}, set(), {}) is None
    assert _step_payload_for({"event": "on_chain_end", "name": "router"}, set(), {}) is None
    assert _step_payload_for({"event": "on_chat_model_stream", "name": "x"}, set(), {}) is None


def test_describe_tool_call_never_shows_sql_or_table_lists():
    """The query itself (or which tables exist) is never surfaced -- only
    describe_table's schema.table pair is considered safe enough."""
    assert _describe_tool_call("snowflake_acme_finance_query", {"sql": "SELECT * FROM invoices"}) is None
    assert _describe_tool_call("snowflake_acme_finance_list_tables", {}) is None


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


def _step_payloads(res_text: str) -> list[dict]:
    """Every 'step' SSE event's JSON payload, in order, as sent on the wire."""
    payloads = []
    for line in res_text.splitlines():
        line = line.strip()
        if line.startswith("data: {") and '"step"' in line:
            payloads.append(json.loads(line[len("data: "):]))
    return payloads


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


async def test_no_generic_searching_step_alongside_a_real_tool_call(client, auth_headers, tool_step_chat_env):
    """The "tools" node used to always emit a generic 'searching' step before
    the specific tool_call step -- misleading when the tool that actually ran
    wasn't a search at all (e.g. execute_code), and redundant noise even when
    it was, since tool_call already carries the real tool name."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What's the standard liability cap?", "agent": "step-test"},
    )
    assert res.status_code == 200

    steps = [p.get("step") for p in _step_payloads(res.text)]
    assert "searching" not in steps, steps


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


@pytest.fixture
async def multi_round_tool_step_chat_env(monkeypatch, session_factory):
    """A ReAct loop that calls a tool twice before answering -- the shape that
    produced a wall of duplicate 'thinking'/'searching' steps in production
    with no distinct entry for either tool call (regression for both bugs)."""
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)

    round_one = AIMessage(
        content="", tool_calls=[{"name": "web_search", "args": {"query": "vendor liability caps"}, "id": "call_1"}],
    )
    round_two = AIMessage(
        content="", tool_calls=[{"name": "web_search", "args": {"query": "insurance coverage limits"}, "id": "call_2"}],
    )
    final_msg = AIMessage(content="Here's what I found across both searches.")

    def fake_chat_model(model: str, temperature: float = 0.3, reasoning_effort=None):
        return _ScriptedChatModel(responses=[round_one, round_two] + [final_msg] * 6)

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="multi-step-test", name="Data Analyst", agent_type="standard", tools=["web_search"], is_published=True,
        ))
        await session.commit()

    agent_registry = {
        "multi-step-test": AgentSpec(
            slug="multi-step-test", name="Data Analyst", description="test agent",
            system_prompt="You are helpful.", tools=["web_search"],
        ),
    }
    agent_settings = {"multi-step-test": {"model": None, "system_prompt": None, "connected_sources": None}}

    runtime = AgentRuntime()
    runtime.agent_registry = agent_registry
    runtime.graph = graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings)
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_each_tool_call_in_a_loop_gets_its_own_distinct_step(client, auth_headers, multi_round_tool_step_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "Compare liability and insurance limits.", "agent": "multi-step-test"},
    )
    assert res.status_code == 200

    tool_call_steps = [p for p in _step_payloads(res.text) if p.get("step") == "tool_call"]
    queries = [p.get("detail") for p in tool_call_steps]
    assert "vendor liability caps" in queries, queries
    assert "insurance coverage limits" in queries, queries


async def test_no_consecutive_duplicate_step_events(client, auth_headers, multi_round_tool_step_chat_env):
    """astream_events fires 'thinking' on both on_chain_start and every
    on_chain_stream chunk for the same node -- these must collapse to one
    step event, not flood the stream (and the frontend's step history) with
    repeats of the exact same entry."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "Compare liability and insurance limits.", "agent": "multi-step-test"},
    )
    assert res.status_code == 200

    steps = _step_payloads(res.text)
    for prev, curr in zip(steps, steps[1:]):
        assert prev != curr, f"consecutive duplicate step events: {prev}"
