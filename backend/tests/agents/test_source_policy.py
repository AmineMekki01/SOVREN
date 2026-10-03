"""Regression tests for server-side knowledge-source access policy."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.domains.agents.specialties import deep_research
from app.domains.agents.specialties.deep_research import DeepResearchConfig
from app.domains.agents.tools.source_policy import resolve_allowed_source_ids


def test_source_policy_normalizes_empty_and_deduplicates_configured_ids():
    assert resolve_allowed_source_ids("user-1", {"connected_sources": None}) == []
    assert resolve_allowed_source_ids("user-1", {"connected_sources": []}) == []
    assert resolve_allowed_source_ids(
        "user-1", {"connected_sources": ["hr-uuid", "hr-uuid", " ", 12]}
    ) == ["hr-uuid"]


@pytest.mark.asyncio
async def test_legacy_slug_is_resolved_to_the_tenant_scoped_source_uuid():
    """The session is tenant-scoped; only its tenant's duplicate slug resolves."""
    from app.domains.agents.runtime.loader import AgentRuntime

    tenant_hr_id = uuid.uuid4()

    class TenantScopedResult:
        def all(self):
            return [SimpleNamespace(slug="hr", id=tenant_hr_id)]

    class TenantScopedSession:
        async def scalars(self, _statement):
            # Represents the DB result after tenant RLS has excluded another
            # tenant's knowledge source with the same "hr" slug.
            return TenantScopedResult()

    resolved = await AgentRuntime()._normalize_sources(TenantScopedSession(), ["hr"])

    assert resolved == [str(tenant_hr_id)]


@pytest.mark.asyncio
async def test_deep_research_retrieve_uses_the_same_configured_source_policy(monkeypatch):
    captured = {}

    async def fake_retrieve(_query, source_ids, top_k=5, citation_registry=None, budget=None):
        captured["source_ids"] = source_ids
        captured["top_k"] = top_k
        return "HR policy", []

    monkeypatch.setattr(deep_research, "_retrieve_and_format", fake_retrieve)
    tools = deep_research._get_research_tools(
        DeepResearchConfig(search_tools=["retrieve"], connected_sources=["hr-source"])
    )
    retrieve = next(tool for tool in tools if tool.name == "retrieve")

    result = await retrieve.ainvoke({"query": "benefits", "sources": ["finance-source"]})

    assert captured["source_ids"] == ["hr-source"]
    assert json.loads(result)["text"] == "HR policy"


@pytest.mark.asyncio
async def test_deep_research_with_no_configured_sources_does_not_retrieve(monkeypatch):
    called = False

    async def should_not_run(_query, source_ids, top_k=5, citation_registry=None, budget=None):
        nonlocal called
        called = True
        return "unexpected", []

    monkeypatch.setattr(deep_research, "_retrieve_and_format", should_not_run)
    tools = deep_research._get_research_tools(
        DeepResearchConfig(search_tools=["retrieve"], connected_sources=[])
    )
    retrieve = next(tool for tool in tools if tool.name == "retrieve")
    result = await retrieve.ainvoke({"query": "benefits"})

    assert not called
    assert json.loads(result)["text"] == "No knowledge sources are configured for this agent."
