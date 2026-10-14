"""Typed retrieval outcomes: no_match vs unavailable, the score floor,
off-loop sparse inference, and configured top_k propagation."""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage
from qdrant_client import models

import app.domains.agents.graph.builder as graph_module
import app.domains.knowledge.services.rag as rag_module
from app.core.execution_context import (
    ExecutionContext,
    reset_execution_context,
    set_execution_context,
)
from app.domains.agents.specialties import deep_research
from app.domains.agents.tools import builtins as tools
from app.domains.agents.specialties.deep_research import DeepResearchConfig
from app.domains.knowledge.services.rag import (
    RAGService,
    RetrievalResult,
    RetrievalStatus,
)

pytestmark = pytest.mark.asyncio


def _service() -> RAGService:
    """A RAGService with all I/O mocked; collection assumed ready."""
    rag = RAGService.__new__(RAGService)
    rag._collection_ready = True
    rag._collection_name = "knowledge_active"
    rag.embeddings = MagicMock()
    rag.embeddings.aembed_query = AsyncMock(return_value=[0.1] * 8)
    rag.qdrant = MagicMock()
    rag.qdrant.query_points = AsyncMock(
        return_value=SimpleNamespace(points=[])
    )
    rag._embed_sparse = MagicMock(return_value=None)
    return rag


def _point(score: float, source_id: str = "src1") -> SimpleNamespace:
    return SimpleNamespace(
        id=f"p-{source_id}-{score}",
        score=score,
        payload={
            "text": "passage",
            "source_id": source_id,
            "title": "Doc",
            "knowledge_source_id": source_id,
        },
    )


async def test_retrieve_returns_ok_with_chunks():
    rag = _service()
    rag.qdrant.query_points = AsyncMock(
        return_value=SimpleNamespace(points=[_point(0.5), _point(0.3)])
    )

    result = await rag.retrieve("policy", source_ids=["src1"], top_k=5)

    assert result.status == RetrievalStatus.OK
    assert [c.score for c in result.chunks] == [0.5, 0.3]
    assert result.mode == "dense"  # sparse model stubbed unavailable
    assert result.candidates == 2
    assert result.duration_ms >= 0


async def test_retrieve_no_match_when_index_returns_nothing():
    result = await _service().retrieve("nothing", source_ids=["s"])

    assert result.status == RetrievalStatus.NO_MATCH
    assert result.chunks == []


async def test_retrieve_no_match_when_all_below_score_floor():
    rag = _service()
    rag.qdrant.query_points = AsyncMock(
        return_value=SimpleNamespace(points=[_point(0.05), _point(0.02)])
    )

    result = await rag.retrieve("noise", source_ids=["s"])

    assert result.status == RetrievalStatus.NO_MATCH
    assert result.chunks == []


async def test_retrieve_floor_keeps_strong_hits_drops_tail():
    rag = _service()
    rag.qdrant.query_points = AsyncMock(
        return_value=SimpleNamespace(points=[_point(0.5), _point(0.05)])
    )

    result = await rag.retrieve("policy", source_ids=["s"])

    assert result.status == RetrievalStatus.OK
    assert [c.score for c in result.chunks] == [0.5]


async def test_retrieve_unavailable_when_embedding_fails():
    rag = _service()
    rag.embeddings.aembed_query = AsyncMock(side_effect=RuntimeError("down"))

    result = await rag.retrieve("x", source_ids=["s"])

    assert result.status == RetrievalStatus.UNAVAILABLE
    assert result.detail == "embedding"
    assert result.chunks == []


async def test_retrieve_unavailable_when_qdrant_fails():
    rag = _service()
    rag.qdrant.query_points = AsyncMock(side_effect=RuntimeError("down"))

    result = await rag.retrieve("x", source_ids=["s"])

    assert result.status == RetrievalStatus.UNAVAILABLE
    assert result.detail == "vector_store"


async def test_retrieve_unavailable_when_collection_check_fails():
    rag = _service()
    rag._collection_ready = False
    rag.ensure_collection = AsyncMock(side_effect=RuntimeError("down"))

    result = await rag.retrieve("x", source_ids=["s"])

    assert result.status == RetrievalStatus.UNAVAILABLE


async def test_sparse_embed_runs_off_the_event_loop():
    rag = _service()
    main_thread = threading.current_thread()
    seen = {}

    def fake_sparse(_texts):
        seen["thread"] = threading.current_thread()
        return [models.SparseVector(indices=[1], values=[0.5])]

    rag._embed_sparse = fake_sparse
    rag.qdrant.query_points = AsyncMock(
        return_value=SimpleNamespace(points=[_point(0.9)])
    )

    result = await rag.retrieve("x", source_ids=["s"])

    assert seen["thread"] is not main_thread
    assert result.mode == "hybrid"
    # sparse prefetch joined the dense one (two prefetch legs)
    assert len(rag.qdrant.query_points.call_args.kwargs["prefetch"]) == 2


async def test_dense_and_sparse_query_embeddings_run_concurrently(monkeypatch):
    rag = _service()
    dense_started = asyncio.Event()
    sparse_started = asyncio.Event()

    async def dense(query):
        dense_started.set()
        await sparse_started.wait()
        return [0.1] * 8

    async def sparse(fn, texts):
        sparse_started.set()
        await dense_started.wait()
        return [models.SparseVector(indices=[1], values=[0.5])]

    rag.embeddings.aembed_query = dense
    monkeypatch.setattr(rag_module, "_run_sparse", sparse)

    result = await asyncio.wait_for(rag.retrieve("policy", source_ids=["src1"]), timeout=2)
    assert result.mode == "hybrid"
    assert len(rag.qdrant.query_points.call_args.kwargs["prefetch"]) == 2


async def test_sparse_failure_falls_back_to_dense_search():
    rag = _service()
    rag._embed_sparse = MagicMock(side_effect=RuntimeError("sparse unavailable"))
    result = await rag.retrieve("policy", source_ids=["src1"])
    assert result.status == RetrievalStatus.NO_MATCH
    assert result.mode == "dense"
    assert len(rag.qdrant.query_points.call_args.kwargs["prefetch"]) == 1


async def test_dense_failure_cancels_and_drains_sparse_embedding(monkeypatch):
    rag = _service()
    sparse_started = asyncio.Event()
    sparse_finished = asyncio.Event()

    async def dense(query):
        await sparse_started.wait()
        raise RuntimeError("dense unavailable")

    async def sparse(fn, texts):
        sparse_started.set()
        try:
            await asyncio.Event().wait()
        finally:
            sparse_finished.set()

    rag.embeddings.aembed_query = dense
    monkeypatch.setattr(rag_module, "_run_sparse", sparse)
    result = await asyncio.wait_for(rag.retrieve("policy", source_ids=["src1"]), timeout=2)
    assert result.status == RetrievalStatus.UNAVAILABLE
    assert result.detail == "embedding"
    assert sparse_finished.is_set()
    rag.qdrant.query_points.assert_not_awaited()


async def test_retrieve_scales_prefetch_with_top_k():
    rag = _service()
    await rag.retrieve("x", source_ids=["s"], top_k=7)

    kwargs = rag.qdrant.query_points.call_args.kwargs
    assert kwargs["prefetch"][0].limit == 21   # top_k * 3
    assert kwargs["limit"] == 14               # top_k * 2


async def test_format_abstains_when_retrieval_unavailable(monkeypatch):
    fake_rag = MagicMock()
    fake_rag.retrieve = AsyncMock(
        return_value=RetrievalResult(
            status=RetrievalStatus.UNAVAILABLE,
            chunks=[],
            detail="vector_store",
        )
    )
    monkeypatch.setattr(tools, "get_rag_service", lambda: fake_rag)

    text, sources = await tools._retrieve_and_format("q", source_ids=["s"])

    assert "temporarily unavailable" in text
    assert "trying again" in text
    assert sources == []


async def test_format_treats_unexpected_raise_as_unavailable(monkeypatch):
    fake_rag = MagicMock()
    fake_rag.retrieve = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(tools, "get_rag_service", lambda: fake_rag)

    text, sources = await tools._retrieve_and_format("q", source_ids=["s"])

    assert "temporarily unavailable" in text
    assert sources == []


async def test_format_reports_no_match_distinctly(monkeypatch):
    fake_rag = MagicMock()
    fake_rag.retrieve = AsyncMock(
        return_value=RetrievalResult(status=RetrievalStatus.NO_MATCH, chunks=[])
    )
    monkeypatch.setattr(tools, "get_rag_service", lambda: fake_rag)

    text, sources = await tools._retrieve_and_format("q", source_ids=["s"])

    assert text == "No relevant documents found in the knowledge base."
    assert sources == []


async def test_format_records_diagnostics_in_protected_trace(monkeypatch):
    recorded = []
    monkeypatch.setattr(
        tools, "record_retrieval_stats", lambda tid, stats: recorded.append((tid, stats))
    )
    fake_rag = MagicMock()
    fake_rag.retrieve = AsyncMock(
        return_value=RetrievalResult(
            status=RetrievalStatus.OK,
            chunks=[],
            mode="hybrid",
            candidates=9,
            duration_ms=12.5,
        )
    )
    monkeypatch.setattr(tools, "get_rag_service", lambda: fake_rag)

    token = set_execution_context(ExecutionContext(trace_id="trace-1"))
    try:
        await tools._retrieve_and_format("q", source_ids=["s"], top_k=7)
    finally:
        reset_execution_context(token)

    assert recorded[0][0] == "trace-1"
    stats = recorded[0][1]
    assert stats["status"] == "ok"
    assert stats["mode"] == "hybrid"
    assert stats["top_k"] == 7
    assert stats["candidates"] == 9
    assert stats["duration_ms"] == 12.5


async def test_tools_node_passes_configured_top_k(monkeypatch):
    captured = {}

    async def fake_retrieve(_query, *, source_ids, top_k=5, citation_registry=None, budget=None):
        captured["top_k"] = top_k
        return "text", []

    monkeypatch.setattr(graph_module, "_retrieve_and_format", fake_retrieve)

    node = graph_module.make_tools_node(
        agent_settings={
            "general": {"connected_sources": ["s1"], "retrieval_top_k": 7}
        }
    )
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "retrieve", "args": {"query": "x"}}],
            )
        ],
        "current_agent": "general",
        "sources": [],
    }

    await node(state)

    assert captured["top_k"] == 7


async def test_deep_research_retrieve_uses_configured_top_k(monkeypatch):
    captured = {}

    async def fake_retrieve(_query, source_ids, top_k=5, citation_registry=None, budget=None):
        captured["top_k"] = top_k
        return "text", []

    monkeypatch.setattr(deep_research, "_retrieve_and_format", fake_retrieve)
    tools_list = deep_research._get_research_tools(
        DeepResearchConfig(
            search_tools=["retrieve"],
            connected_sources=["hr-source"],
            retrieval_top_k=9,
        )
    )
    retrieve = next(t for t in tools_list if t.name == "retrieve")

    await retrieve.ainvoke({"query": "benefits"})

    assert captured["top_k"] == 9
