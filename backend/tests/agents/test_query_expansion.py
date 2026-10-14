"""_expand_query rewrites RAG search queries using the platform's configured
internal model rather than whatever model the calling agent is configured
with -- it's a throwaway rewrite, not a task that needs the agent's own
model."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

import app.domains.agents.graph.builder as graph_module
from app.core.execution_context import (
    ExecutionContext,
    reset_execution_context,
    set_execution_context,
)
from app.domains.agents.graph.builder import _expand_query

pytestmark = pytest.mark.asyncio


def _fake_llm(reply: str) -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=MagicMock(content=reply))
    return llm


async def test_expand_query_uses_the_resolved_internal_model_by_default(monkeypatch):
    monkeypatch.setattr(
        graph_module, "resolve_internal_model", AsyncMock(return_value="mistral-small-2603"),
    )
    mock_get_chat_model = MagicMock(return_value=_fake_llm("vacation policy PTO days"))
    monkeypatch.setattr(graph_module, "get_chat_model", mock_get_chat_model)

    result = await _expand_query("what is the vacation policy")

    assert result == "vacation policy PTO days"
    mock_get_chat_model.assert_called_once_with("mistral-small-2603", temperature=0.1)


async def test_expand_query_honors_an_explicit_model_override(monkeypatch):
    mock_get_chat_model = MagicMock(return_value=_fake_llm("rewritten"))
    monkeypatch.setattr(graph_module, "get_chat_model", mock_get_chat_model)

    await _expand_query("what is the vacation policy", model="glm-5.2")

    mock_get_chat_model.assert_called_once_with("glm-5.2", temperature=0.1)


async def test_expand_query_skips_short_queries_without_calling_the_model(monkeypatch):
    mock_get_chat_model = MagicMock()
    monkeypatch.setattr(graph_module, "get_chat_model", mock_get_chat_model)

    result = await _expand_query("PTO")

    assert result == "PTO"
    mock_get_chat_model.assert_not_called()


async def test_expand_query_records_token_usage_when_a_workflow_is_running(monkeypatch):
    """Regression: RAG query expansion calls the model directly, outside
    make_agent_node's own tracking -- when it happens inside a turn
    (execution context active), that cost must still be
    recorded, or a workflow's query-expansion calls are a free lunch."""
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=MagicMock(
        content="vacation policy PTO days",
        usage_metadata={"input_tokens": 12, "output_tokens": 5},
    ))
    monkeypatch.setattr(graph_module, "get_chat_model", MagicMock(return_value=llm))
    monkeypatch.setattr(
        graph_module, "resolve_internal_model", AsyncMock(return_value="mistral-small-2603"),
    )
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)

    token = set_execution_context(ExecutionContext(user_id="user-1", conversation_id="conv-1", agent_slug="hr"))
    try:
        await _expand_query("what is the vacation policy")
    finally:
        reset_execution_context(token)
    await asyncio.sleep(0)

    record_usage.assert_called_once_with(
        user_id="user-1", agent_slug="hr", model="mistral-small-2603",
        input_tokens=12, output_tokens=5, conversation_id="conv-1",
        operation="query_expansion",
    )


async def test_expand_query_does_not_record_usage_outside_a_turn(monkeypatch):
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=MagicMock(
        content="vacation policy PTO days",
        usage_metadata={"input_tokens": 12, "output_tokens": 5},
    ))
    monkeypatch.setattr(graph_module, "get_chat_model", MagicMock(return_value=llm))
    monkeypatch.setattr(
        graph_module, "resolve_internal_model", AsyncMock(return_value="mistral-small-2603"),
    )
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)

    await _expand_query("what is the vacation policy")
    await asyncio.sleep(0)

    record_usage.assert_not_called()


@pytest.mark.parametrize(("mode_state", "expands"), [
    ({"mode": "quick"}, False),
    ({"mode": "auto", "effective_mode": "quick"}, False),
    ({"mode": "mid", "effective_mode": "quick"}, False),
    ({"mode": "mid"}, True),
    ({"mode": "deep"}, True),
    ({"mode": "quick", "effective_mode": "mid"}, True),
    ({}, True),
])
async def test_retrieval_skips_query_expansion_in_quick_mode(monkeypatch, mode_state, expands):
    query = "what is the vacation policy"
    expansion = AsyncMock(return_value="vacation policy PTO days")
    source = {"id": "pto-doc", "rank": 1, "title": "Vacation policy"}
    retrieve = AsyncMock(return_value=("Policy content", [source]))
    monkeypatch.setattr(graph_module, "_expand_query", expansion)
    monkeypatch.setattr(graph_module, "_retrieve_and_format", retrieve)
    node = graph_module.make_tools_node({"hr": {"connected_sources": ["hr-source"]}})

    result = await node({
        "messages": [AIMessage(content="", tool_calls=[{
            "name": "retrieve", "args": {"query": query}, "id": "retrieve-1",
        }])],
        "current_agent": "hr",
        **mode_state,
    })

    if expands:
        expansion.assert_awaited_once_with(query)
    else:
        expansion.assert_not_called()
    retrieve.assert_awaited_once()
    assert retrieve.call_args.args[0] == ("vacation policy PTO days" if expands else query)
    assert retrieve.call_args.kwargs["source_ids"] == ["hr-source"]
    assert result["messages"][0].content == "Policy content"
    assert result["sources"] == [source]
