"""Citation registry: stable rank per source id for the whole response.

Two searches returning overlapping sources must reuse one rank, a rank must
never switch documents mid-turn, and answer markers that resolve to no
registered source get flagged instead of linkified.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

import app.domains.agents.graph.builder as graph_module
from app.domains.agents.specialties import deep_research
from app.domains.agents.tools import registry as tool_registry_module
from app.domains.agents.citations import (
    apply_citation_registry,
    rank_for,
    unmatched_citation_ranks,
)
from app.domains.agents.specialties.deep_research import DeepResearchConfig
from app.domains.knowledge.services.rag import RetrievalResult, RetrievalStatus

pytestmark = pytest.mark.asyncio


def _chunk(source_id: str, title: str = "Doc", score: float = 0.9):
    return SimpleNamespace(
        id=f"chunk-{source_id}",
        text=f"passage from {source_id}",
        score=score,
        source_id=source_id,
        source_title=title,
        page=None,
        rank=1,
        source_url=None,
    )


def _rag_returning(chunks_per_call):
    fake = MagicMock()
    fake.retrieve = AsyncMock(
        side_effect=[
            RetrievalResult(status=RetrievalStatus.OK, chunks=chunks)
            for chunks in chunks_per_call
        ]
    )
    return fake


def test_rank_for_assigns_and_reuses():
    registry = {}
    assert rank_for(registry, "a") == (1, True)
    assert rank_for(registry, "b") == (2, True)
    assert rank_for(registry, "a") == (1, False)


def test_rank_for_continues_after_seed_gaps():
    registry = {"attachment": 2}
    assert rank_for(registry, "doc") == (3, True)


def test_apply_registry_renumbers_without_colliding():
    """Local rank 1 -> canonical 3 while local rank 3 -> canonical 4: a naive
    single-pass replace would rewrite the just-created [3] again. The
    sentinel two-pass rewrite must not."""
    registry = {"existing": 1, "other": 2}
    sources = [
        {"rank": 1, "id": "w1", "title": "W1"},
        {"rank": 3, "id": "w3", "title": "W3"},
    ]
    text = "see [1] and [3]"

    out = apply_citation_registry(text, sources, registry)

    assert out == "see [3] and [4]"
    assert sources[0]["rank"] == 3
    assert sources[1]["rank"] == 4


def test_apply_registry_reuses_rank_for_repeat_source():
    registry = {"doc-a": 1}
    sources = [{"rank": 1, "id": "doc-a", "title": "A"}]

    out = apply_citation_registry("hit [1]", sources, registry)

    assert out == "hit [1]"
    assert sources[0]["rank"] == 1
    assert registry == {"doc-a": 1}


def test_unmatched_citation_ranks():
    sources = [{"rank": 1}, {"rank": 3}]
    assert unmatched_citation_ranks("text [1] and [2] and [3]", sources) == [2]
    assert unmatched_citation_ranks("none", []) == []


async def test_second_search_keeps_ranks_stable(monkeypatch):
    """One registry across tool calls: a source found twice keeps its rank,
    a new source continues the sequence -- the CITE-01 failure mode was a
    second retrieve restarting at [1] for a different document."""
    import app.domains.agents.tools.builtins as tools_module

    fake_rag = _rag_returning([[_chunk("docA")], [_chunk("docA"), _chunk("docB")]])
    monkeypatch.setattr(tools_module, "get_rag_service", lambda: fake_rag)

    node = graph_module.make_tools_node(
        agent_settings={"general": {"connected_sources": ["ks-1"]}}
    )

    def _state(registry, sources):
        return {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c1", "name": "retrieve", "args": {"query": "x"}}],
                )
            ],
            "current_agent": "general",
            "sources": sources,
            "_citation_registry": registry,
        }

    first = await node(_state({}, []))
    second = await node(_state(first["_citation_registry"], first["sources"]))

    registry = second["_citation_registry"]
    assert registry == {"docA": 1, "docB": 2}

    # docA still ranks 1 in the second tool output text; docB gets 2.
    text2 = second["messages"][0].content
    assert "[1]" in text2 and "[2]" in text2

    # Sources list holds each document once.
    ids = [s["id"] for s in second["sources"]]
    assert ids == ["docA", "docB"]
    assert [s["rank"] for s in second["sources"]] == [1, 2]


async def test_attachment_ranks_survive_retrieval(monkeypatch):
    """Attachments seed the registry (ranks 1..N); retrieved sources continue
    after them instead of reusing rank 1."""
    import app.domains.agents.tools.builtins as tools_module

    fake_rag = _rag_returning([[_chunk("docA")]])
    monkeypatch.setattr(tools_module, "get_rag_service", lambda: fake_rag)

    node = graph_module.make_tools_node(
        agent_settings={"general": {"connected_sources": ["ks-1"]}}
    )
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "retrieve", "args": {"query": "x"}}],
            )
        ],
        "current_agent": "general",
        "sources": [{"rank": 1, "id": "att-1", "title": "upload.pdf"}],
        "_citation_registry": {"att-1": 1},
    }

    result = await node(state)

    assert result["sources"][-1]["rank"] == 2
    assert "[2]" in result["messages"][0].content


async def test_web_search_sources_join_the_registry(monkeypatch):
    import app.domains.agents.tools.builtins as tools_module

    fake_rag = _rag_returning([[_chunk("docA")]])
    monkeypatch.setattr(tools_module, "get_rag_service", lambda: fake_rag)

    web_payload = {
        "text": "found [1] Alpha\n\n---\n\n[2] Beta",
        "sources": [
            {"rank": 1, "title": "Alpha", "url": "https://a", "id": "https://a"},
            {"rank": 2, "title": "Beta", "url": "https://b", "id": "https://b"},
        ],
        "billable": False,
    }
    fake_web = MagicMock()
    fake_web.ainvoke = AsyncMock(return_value=json.dumps(web_payload))
    monkeypatch.setitem(tool_registry_module.TOOL_REGISTRY, "web_search", fake_web)

    node = graph_module.make_tools_node(
        agent_settings={"general": {"selected_tools": ["web_search"], "connected_sources": ["ks-1"]}}
    )

    def _state(registry, sources, tool_call):
        return {
            "messages": [AIMessage(content="", tool_calls=[tool_call])],
            "current_agent": "general",
            "sources": sources,
            "_citation_registry": registry,
        }

    first = await node(
        _state({}, [], {"id": "c1", "name": "retrieve", "args": {"query": "x"}})
    )
    second = await node(
        _state(
            first["_citation_registry"],
            first["sources"],
            {"id": "c2", "name": "web_search", "args": {"query": "y"}},
        )
    )

    text = second["messages"][0].content
    assert "[2]" in text and "[3]" in text and "[1]" not in text
    ranks = {s["id"]: s["rank"] for s in second["sources"]}
    assert ranks == {"docA": 1, "https://a": 2, "https://b": 3}


async def test_deep_research_shares_one_registry_across_calls(monkeypatch):
    import app.domains.agents.tools.builtins as tools_module

    fake_rag = _rag_returning([[_chunk("docA")], [_chunk("docB")]])
    monkeypatch.setattr(tools_module, "get_rag_service", lambda: fake_rag)

    config = DeepResearchConfig(
        search_tools=["retrieve"], connected_sources=["ks-1"]
    )
    tools_list = deep_research._get_research_tools(config)
    retrieve = next(t for t in tools_list if t.name == "retrieve")

    first = json.loads(await retrieve.ainvoke({"query": "a"}))
    second = json.loads(await retrieve.ainvoke({"query": "b"}))

    assert first["sources"][0]["rank"] == 1
    assert second["sources"][0]["rank"] == 2
    assert "[2]" in second["text"]
