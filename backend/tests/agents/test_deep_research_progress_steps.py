"""Deep research's internal run_deep_research() already yields a "progress"
event per research phase (planning, supervising, searching, compressing,
writing_report, resuming) -- but the deep-research agent node that consumes
it only ever looked at "report"/"sources"/"clarification"/"error", so those
progress events were silently dropped and the live step ticker showed nothing
but this node's own "thinking" entry for the entire research run.
"""
import pytest
from langchain_core.messages import HumanMessage

from app.domains.agents.specialties import deep_research as deep_research_module
from app.domains.agents.graph import builder as graph_module
from app.domains.agents.graph.builder import make_agent_node
from app.domains.agents.runtime.registry import AgentSpec

pytestmark = pytest.mark.asyncio


async def _fake_run_deep_research(**kwargs):
    yield {"type": "progress", "step": "clarifying", "detail": "Analyzing your research request..."}
    yield {"type": "progress", "step": "planning", "detail": "Creating research plan..."}
    yield {"type": "progress", "step": "searching", "detail": "Searching the web..."}
    yield {"type": "sources", "sources": []}
    yield {"type": "progress", "step": "writing_report", "detail": "Writing final report..."}
    yield {"type": "report", "content": "Final report text."}


async def test_deep_research_node_forwards_progress_events_as_custom_events(monkeypatch):
    monkeypatch.setattr(deep_research_module, "run_deep_research", _fake_run_deep_research)

    dispatched: list[tuple[str, dict]] = []

    async def fake_dispatch(name, data, *args, **kwargs):
        dispatched.append((name, data))

    monkeypatch.setattr(graph_module, "adispatch_custom_event", fake_dispatch)

    spec = AgentSpec(slug="research-agent", name="Deep Research", description="test", agent_type="deep_research")
    node = make_agent_node(spec, agent_type="deep_research", research_config={})

    state = {"messages": [HumanMessage(content="What's the market size for widgets?")]}
    result = await node(state)

    assert result["messages"][0].content == "Final report text."
    assert dispatched == [
        ("progress", {"step": "clarifying", "detail": "Analyzing your research request..."}),
        ("progress", {"step": "planning", "detail": "Creating research plan..."}),
        ("progress", {"step": "searching", "detail": "Searching the web..."}),
        ("progress", {"step": "writing_report", "detail": "Writing final report..."}),
    ]
