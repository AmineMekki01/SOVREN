"""_expand_query rewrites RAG search queries using the platform's configured
internal model rather than whatever model the calling agent is configured
with -- it's a throwaway rewrite, not a task that needs the agent's own
model."""

from unittest.mock import AsyncMock, MagicMock

import pytest

import app.domains.agents.graph as graph_module
from app.domains.agents.graph import _expand_query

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
