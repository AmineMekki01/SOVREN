"""Regressions for capability checks and valid active context."""

from unittest.mock import AsyncMock
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool

from app.domains.agents.graph import builder
from app.domains.agents.graph.context import HistoryBudgetError, trim_history
from app.domains.agents.runtime.registry import AgentSpec


class Counter:
    def get_num_tokens(self, text):
        return len(text)


def call(name="web_search", call_id="c1", **args):
    return {"id": call_id, "name": name, "args": args}


def test_trim_preserves_latest_question_and_complete_parallel_tools():
    active = [
        HumanMessage(content="latest question"),
        AIMessage(content="", tool_calls=[call(query="a"), call(call_id="c2", query="b")]),
        ToolMessage(content="second result", tool_call_id="c2"),
        ToolMessage(content="first result", tool_call_id="c1"),
        SystemMessage(content="Keep the original decision"),
    ]
    history = [HumanMessage(content="old " * 500), AIMessage(content="old answer"), *active]
    assert trim_history(history, 1000, Counter()) == active


@pytest.mark.parametrize("budget", [0, -1, 10])
def test_oversized_question_is_an_explicit_failure_instead_of_empty_or_oversized_context(budget):
    with pytest.raises(HistoryBudgetError, match="exceed"):
        trim_history([HumanMessage(content="question " * 100)], budget, Counter())


def test_tool_arguments_count_toward_the_history_budget():
    history = [
        HumanMessage(content="run code"),
        AIMessage(content="", tool_calls=[call("execute_code", code="x" * 10000)]),
        ToolMessage(content="done", tool_call_id="c1"),
    ]
    with pytest.raises(HistoryBudgetError, match="exceed"):
        trim_history(history, 500, Counter())


def test_active_question_can_use_safe_headroom_beyond_the_preferred_history_budget():
    latest = HumanMessage(content="question " * 100)
    history = [HumanMessage(content="old " * 100), AIMessage(content="old answer"), latest]
    assert trim_history(history, 100, Counter(), active_budget=1000) == [latest]


@pytest.mark.parametrize(
    "tail",
    [
        [ToolMessage(content="orphan", tool_call_id="missing")],
        [AIMessage(content="", tool_calls=[call()])],
        [
            AIMessage(content="", tool_calls=[call()]),
            ToolMessage(content="wrong", tool_call_id="other"),
        ],
        [AIMessage(content="", tool_calls=[call(), call()])],
    ],
)
def test_incomplete_active_tool_exchange_is_rejected(tail):
    with pytest.raises(HistoryBudgetError, match="incomplete"):
        trim_history([HumanMessage(content="question"), *tail], 10000, Counter())


def test_incomplete_old_exchange_does_not_pollute_a_new_turn():
    latest = HumanMessage(content="new question")
    history = [
        HumanMessage(content="old question"),
        AIMessage(content="", tool_calls=[call()]),
        latest,
    ]
    assert trim_history(history, 1000, Counter()) == [latest]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["web_search", "execute_code", "company_search"])
async def test_unassigned_tool_names_and_aliases_execute_no_handlers(monkeypatch, name):
    web = AsyncMock()
    code = AsyncMock()
    monkeypatch.setattr(builder, "run_execute_code", code)
    monkeypatch.setattr(builder, "_retrieve_and_format", web)
    monkeypatch.setitem(builder.TOOL_REGISTRY, "web_search", SimpleNamespace(ainvoke=web))
    node = builder.make_tools_node(
        {"a": {"selected_tools": [], "connected_sources": ["s1"]}},
        tool_handler_lookup={"a": {"company_search": "retrieve"}},
    )
    result = await node(
        {"current_agent": "a", "messages": [AIMessage(content="", tool_calls=[call(name)])]}
    )
    assert "not available" in result["messages"][0].content
    assert result["_execute_code_calls"] == 0
    web.assert_not_awaited()
    code.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_recall_requires_the_active_agent_to_have_enabled_it():
    node = builder.make_tools_node({"a": {"selected_tools": []}})
    result = await node(
        {
            "current_agent": "a",
            "messages": [AIMessage(content="", tool_calls=[call("search_history", query="past")])],
        }
    )
    assert "not available" in result["messages"][0].content


@pytest.mark.asyncio
@pytest.mark.parametrize("assigned", [False, True])
async def test_graph_executor_matches_the_model_capabilities(monkeypatch, assigned):
    search = AsyncMock(return_value='{"text":"verified result","sources":[]}')

    async def web_search(query: str) -> str:
        return await search(query)

    monkeypatch.setitem(
        builder.TOOL_REGISTRY,
        "web_search",
        StructuredTool.from_function(coroutine=web_search, name="web_search", description="Search"),
    )

    def fake_agent(*args, **kwargs):
        async def node(state):
            response = (
                AIMessage(content="done")
                if state["messages"][-1].type == "tool"
                else AIMessage(content="", tool_calls=[call(query="test")])
            )
            return {
                "messages": [response],
                "response_text": response.content,
                "effective_mode": "quick",
                "agent_type": "standard",
                "step_count": 1,
            }

        return node

    monkeypatch.setattr(builder, "_build_standard_agent_node", fake_agent)
    spec = AgentSpec(slug="a", name="A", description="", tools=["web_search"] if assigned else [])
    # Deliberately inconsistent lower-level settings must not widen what was
    # actually bound for this agent by the shared capability construction.
    graph = builder.build_graph(
        agent_registry={"a": spec}, agent_settings={"a": {"selected_tools": ["web_search"]}}
    )
    result = await graph.ainvoke(
        {"forced_agent": "a", "current_agent": "a", "messages": [HumanMessage(content="search")]}
    )
    assert result["response_text"] == "done"
    assert search.await_count == int(assigned)
    tool_result = next(message for message in result["messages"] if message.type == "tool")
    assert ("not available" in tool_result.content) is not assigned


@pytest.mark.asyncio
async def test_upload_disabled_code_tool_receives_no_dataframe_references(monkeypatch):
    execute = AsyncMock(return_value=("done", {}))
    s3 = AsyncMock()
    monkeypatch.setattr(builder, "run_execute_code", execute)
    monkeypatch.setattr(builder, "resolve_s3_upload_client", s3)
    node = builder.make_tools_node(
        {"a": {"selected_tools": ["execute_code"], "allow_uploads": False}}
    )
    await node(
        {
            "current_agent": "a",
            "messages": [AIMessage(content="", tool_calls=[call("execute_code", code="print(1)")])],
            "pending_attachments": [{"filename": "private.csv"}],
        }
    )
    execute.assert_awaited_once_with("print(1)", [])
    s3.assert_not_awaited()
