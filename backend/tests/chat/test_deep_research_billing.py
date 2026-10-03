"""Cost-reservation regressions for Deep Research WebSocket runs."""

import pytest

from app.domains.agents.specialties.deep_research import DeepResearchConfig
from app.domains.chat.routers import ws as chat_ws


def test_deep_research_reservation_covers_the_configured_workflow_envelope(monkeypatch):
    """A reservation must include clarification, every bounded research unit,
    compression, reporting, and the maximum number of billable searches -- not
    one representative research-model call."""
    estimates = {"clarify": 1.0, "research": 2.0, "compress": 3.0, "report": 5.0}
    monkeypatch.setattr(
        chat_ws,
        "estimate_message_cost_usd",
        lambda model, mode: estimates[model],
    )

    config = DeepResearchConfig(
        max_researcher_iterations=2,
        max_concurrent_research_units=3,
        max_react_tool_calls=4,
        clarification_model="clarify",
        research_model="research",
        compression_model="compress",
        final_report_model="report",
        search_tools=["web_search"],
    )

    # 1 clarification + (1 brief + 3 supervisor + 24 researcher) research
    # calls + 6 compressions + 1 report + 24 Linkup search calls.
    expected = 1 + (2 * 28) + (3 * 6) + 5 + (0.005 * 24)
    assert chat_ws._estimate_deep_research_cost_usd(config) == pytest.approx(expected)


def test_deep_research_reservation_excludes_search_only_when_search_is_disabled(monkeypatch):
    monkeypatch.setattr(chat_ws, "estimate_message_cost_usd", lambda _model, _mode: 1.0)
    common = dict(
        max_researcher_iterations=1,
        max_concurrent_research_units=1,
        max_react_tool_calls=2,
    )

    without_search = chat_ws._estimate_deep_research_cost_usd(
        DeepResearchConfig(**common, search_tools=["retrieve"])
    )
    with_search = chat_ws._estimate_deep_research_cost_usd(
        DeepResearchConfig(**common, search_tools=["web_search"])
    )

    assert with_search - without_search == pytest.approx(0.005 * 2)
