"""Regression tests for two ways the deep-research supervisor loop broke
Mistral's strict tool call/result validation (invalid_request_message_order,
code 3230):

1. supervisor_tools() grouped all think_tool results before all ConductResearch
   results instead of preserving the model's original tool_calls order
   ("Unexpected tool call id ... in tool results").
2. An EMPTY ToolMessage content from the compression model returning empty
   output gets silently DROPPED by LiteLLM's Mistral transform
   (_is_empty_assistant_message runs on every role, and a tool message's only
   non-assistant field, tool_call_id, is never inspected). The dropped result
   leaves its tool_call unanswered ("Not the same number of function calls and
   responses" / "Expected last role User or Tool ... but got assistant").
"""

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.domains.agents.specialties.deep_research import (
    DeepResearchConfig,
    compress_research,
    researcher_tools,
    supervisor_tools,
)


@pytest.mark.asyncio
async def test_supervisor_tools_preserves_original_tool_call_order(monkeypatch):
    from app.domains.agents.specialties import deep_research

    class _FakeSubgraph:
        async def ainvoke(self, payload, _config=None):
            return {"compressed_research": f"findings for {payload['research_topic']}", "sources": []}

    class _FakeBuilder:
        def compile(self):
            return _FakeSubgraph()

    monkeypatch.setattr(deep_research, "_build_researcher_subgraph", lambda config: _FakeBuilder())

    tool_calls = [
        {"name": "ConductResearch", "args": {"research_topic": "gpu serving"}, "id": "call_research_1"},
        {"name": "think_tool", "args": {"reflection": "need more on throughput"}, "id": "call_think_1"},
        {"name": "ConductResearch", "args": {"research_topic": "1000 concurrent requests"}, "id": "call_research_2"},
    ]
    most_recent = AIMessage(content="", tool_calls=tool_calls)
    state = {
        "supervisor_messages": [most_recent],
        "research_iterations": 0,
        "research_brief": "brief",
    }
    dr_config = DeepResearchConfig(max_concurrent_research_units=3)

    result = await supervisor_tools(state, dr_config)

    produced_ids = [m.tool_call_id for m in result.update["supervisor_messages"]]
    expected_ids = [tc["id"] for tc in tool_calls]
    assert produced_ids == expected_ids, (
        f"tool result order must match the model's original tool_calls order "
        f"(got {produced_ids}, expected {expected_ids}) or providers with strict "
        f"ordering validation (e.g. Mistral) will reject the next request"
    )


@pytest.mark.asyncio
async def test_supervisor_tools_never_emits_empty_tool_message_content(monkeypatch):
    """A researcher subgraph returning compressed_research='' must not produce
    an empty ToolMessage -- LiteLLM's Mistral transform drops those."""
    from app.domains.agents.specialties import deep_research

    class _FakeSubgraph:
        async def ainvoke(self, _payload, _config=None):
            return {"compressed_research": "", "sources": []}

    class _FakeBuilder:
        def compile(self):
            return _FakeSubgraph()

    monkeypatch.setattr(deep_research, "_build_researcher_subgraph", lambda config: _FakeBuilder())

    most_recent = AIMessage(content="", tool_calls=[
        {"name": "ConductResearch", "args": {"research_topic": "gpu serving"}, "id": "call_1"},
    ])
    state = {"supervisor_messages": [most_recent], "research_iterations": 0}

    result = await supervisor_tools(state, DeepResearchConfig())

    msgs = result.update["supervisor_messages"]
    assert len(msgs) == 1
    assert msgs[0].content.strip(), "empty ToolMessage content gets dropped by LiteLLM's Mistral transform"


@pytest.mark.asyncio
async def test_compress_research_falls_back_to_raw_findings_on_empty_output(monkeypatch):
    """Compression model returning empty content must fall back to the raw
    tool findings instead of propagating '' into a supervisor ToolMessage."""
    from app.domains.agents.specialties import deep_research

    class _EmptyModel:
        async def ainvoke(self, _messages, **kwargs):
            return AIMessage(content="")

    monkeypatch.setattr(deep_research, "get_chat_model", lambda *a, **k: _EmptyModel())

    state = {
        "researcher_messages": [
            HumanMessage(content="topic"),
            AIMessage(content="", tool_calls=[
                {"name": "web_search", "args": {"query": "vllm"}, "id": "ws1"},
            ]),
            ToolMessage(content="vLLM supports continuous batching", name="web_search", tool_call_id="ws1"),
        ],
        "sources": [],
    }

    result = await compress_research(state, DeepResearchConfig())

    assert result["compressed_research"].strip()
    assert "continuous batching" in result["compressed_research"]


def test_deep_research_falls_back_to_generic_slug_outside_a_turn():
    from app.domains.agents.specialties import deep_research

    assert deep_research._turn_identity() == (None, None, "deep_research")


@pytest.mark.asyncio
async def test_compress_research_records_tokens_under_the_agents_own_slug(monkeypatch):
    """Every _dr_record_tokens call site used to hardcode agent_slug=
    "deep_research" regardless of which agent was actually running --
    silently breaking any per-agent usage aggregation (the analytics
    dashboard's adoption/credits columns) for every deep-research agent,
    since every agent's real slug carries a numeric suffix (e.g.
    "deep_research-1") that the literal never matched. The slug now comes
    from the turn's execution context instead of the config object."""
    from app.domains.agents.specialties import deep_research
    from app.core.execution_context import (
        ExecutionContext, reset_execution_context, set_execution_context,
    )

    class _FakeModel:
        async def ainvoke(self, _messages, **kwargs):
            msg = AIMessage(content="synthesized findings")
            msg.usage_metadata = {"input_tokens": 10, "output_tokens": 5}
            return msg

    monkeypatch.setattr(deep_research, "get_chat_model", lambda *a, **k: _FakeModel())

    recorded = {}

    def _fake_record_usage(_response, _model_name, *, agent_slug=None, operation=None):
        recorded["agent_slug"] = agent_slug

    monkeypatch.setattr(deep_research, "record_usage_from_context", _fake_record_usage)

    state = {
        "researcher_messages": [
            HumanMessage(content="topic"),
            AIMessage(content="", tool_calls=[{"name": "web_search", "args": {"query": "x"}, "id": "ws1"}]),
            ToolMessage(content="finding", name="web_search", tool_call_id="ws1"),
        ],
        "sources": [],
    }

    ctx_token = set_execution_context(ExecutionContext(agent_slug="deep_research-1"))
    try:
        await compress_research(state, DeepResearchConfig())
    finally:
        reset_execution_context(ctx_token)

    assert recorded["agent_slug"] == "deep_research-1"


@pytest.mark.asyncio
async def test_researcher_tools_records_each_billable_web_search_and_enforces_budget(monkeypatch):
    """Deep research bypasses the standard graph tool executor, so it must
    meter Linkup itself. The configured per-researcher call limit must also
    apply when one model response contains multiple web-search calls."""
    from app.domains.agents.specialties import deep_research

    class _WebSearch:
        name = "web_search"

        async def ainvoke(self, _args):
            return json.dumps({"text": "result", "sources": [], "billable": True})

    recorded = []

    async def _record_tool_usage(**kwargs):
        recorded.append(kwargs)

    monkeypatch.setattr(deep_research, "_get_research_tools", lambda _config: [_WebSearch()])
    monkeypatch.setattr(deep_research, "_record_tool_usage", _record_tool_usage)

    state = {
        "researcher_messages": [AIMessage(content="", tool_calls=[
            {"name": "web_search", "args": {"query": "first"}, "id": "search-1"},
            {"name": "web_search", "args": {"query": "second"}, "id": "search-2"},
        ])],
        "tool_call_iterations": 1,
        "web_search_calls": 0,
        "sources": [],
    }

    from app.core.execution_context import (
        ExecutionContext, reset_execution_context, set_execution_context,
    )

    ctx_token = set_execution_context(ExecutionContext(
        agent_slug="research-1",
        user_id="00000000-0000-0000-0000-000000000001",
        conversation_id="00000000-0000-0000-0000-000000000002",
    ))
    try:
        result = await researcher_tools(
            state,
            DeepResearchConfig(max_react_tool_calls=1),
        )
    finally:
        reset_execution_context(ctx_token)
    await asyncio.sleep(0)

    assert recorded == [{
        "user_id": "00000000-0000-0000-0000-000000000001",
        "agent_slug": "research-1",
        "tool_name": "web_search",
        "conversation_id": "00000000-0000-0000-0000-000000000002",
    }]
    assert result.update["web_search_calls"] == 1
    assert "budget reached" in result.update["researcher_messages"][1].content


@pytest.mark.asyncio
async def test_research_sources_keep_existing_global_ranks_in_report(monkeypatch):
    from app.domains.agents.specialties import deep_research

    class Search:
        name = "web_search"

        async def ainvoke(self, args):
            return json.dumps({"text": "New evidence [1]", "sources": [{"id": "web", "title": "Web", "rank": 1}]})

    config = DeepResearchConfig(citation_registry={"file": 4})
    monkeypatch.setattr(deep_research, "_get_research_tools", lambda config: [Search()])
    result = await researcher_tools({"researcher_messages": [AIMessage(content="", tool_calls=[
        {"name": "web_search", "args": {}, "id": "search"},
    ])]}, config)
    assert result.update["sources"][0]["rank"] == 5
    assert "[5]" in result.update["researcher_messages"][0].content

    prompts = []

    class Model:
        async def ainvoke(self, messages, **kwargs):
            prompts.append(messages[0].content)
            return AIMessage(content="Report [5]")

    monkeypatch.setattr(deep_research, "get_chat_model", lambda *args, **kwargs: Model())
    report = await deep_research.final_report_generation({"sources": result.update["sources"], "notes": []}, config)
    assert "[5] Web" in prompts[0]
    assert report["final_report"] == "Report [5]"
