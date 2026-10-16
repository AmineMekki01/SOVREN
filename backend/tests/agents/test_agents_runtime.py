"""Tests for cross-worker agent registry invalidation in AgentRuntime.

The app runs multiple uvicorn worker processes, each with its own AgentRuntime
instance holding one compiled graph per tenant. refresh_graph() only drops the
calling process's cached graphs, so a shared redis version counter lets every
other worker notice and drop its own on its next request (refresh_if_stale).
"""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domains.agents.runtime.loader import AgentRuntime


@pytest.mark.asyncio
async def test_verification_policy_follows_draft_and_supports_old_snapshots(session_factory):
    from app.domains.agents.runtime.loader import compile_graph_config, load_graph_config_data
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="policy-test", memory_enabled=True,
                                  draft_config={"memory_verification_policy": "skip_quick"}))
        await session.commit()
        live = await load_graph_config_data(session)
        draft = await load_graph_config_data(session, slug="policy-test")
    assert compile_graph_config(live)[1]["policy-test"]["memory_verification_policy"] == "always"
    assert compile_graph_config(draft)[1]["policy-test"]["memory_verification_policy"] == "skip_quick"
    for row in live["agents"]:
        row.pop("memory_verification_policy", None)
    assert compile_graph_config(live)[1]["policy-test"]["memory_verification_policy"] == "always"

_TID = uuid.UUID("00000000-0000-0000-0000-0000000000aa")

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("live,draft", [(False, True), (True, False)])
async def test_upload_permission_survives_live_draft_and_snapshot_compilation(session_factory, live, draft):
    from app.domains.agents.runtime.loader import compile_graph_config, load_graph_config_data
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="uploads-test", allow_uploads=live, draft_config={"allow_uploads": draft}))
        await session.commit()
        live_data = await load_graph_config_data(session)
        draft_data = await load_graph_config_data(session, slug="uploads-test")
    assert compile_graph_config(live_data)[1]["uploads-test"]["allow_uploads"] is live
    assert compile_graph_config(draft_data)[1]["uploads-test"]["allow_uploads"] is draft
    assert compile_graph_config(live_data)[1]["chat"]["allow_uploads"] is False
    for row in live_data["agents"]:
        row.pop("allow_uploads", None)
    assert compile_graph_config(live_data)[1]["uploads-test"]["allow_uploads"] is True


def _mock_redis(runtime: AgentRuntime, *, get_return: str | None = None, incr_return: int = 1) -> MagicMock:
    fake_redis = MagicMock()
    fake_redis.get = AsyncMock(return_value=get_return)
    fake_redis.incr = AsyncMock(return_value=incr_return)
    runtime._redis = fake_redis
    return fake_redis


async def test_refresh_graph_bumps_shared_version(monkeypatch):
    runtime = AgentRuntime()
    fake_redis = _mock_redis(runtime, incr_return=5)
    runtime._tenant_graphs[_TID] = ({}, object())

    await runtime.refresh_graph()

    assert runtime._tenant_graphs == {}
    fake_redis.incr.assert_awaited_once()
    assert runtime._registry_version == 5


async def test_refresh_if_stale_rebuilds_when_another_worker_bumped_version(monkeypatch):
    runtime = AgentRuntime()
    runtime._registry_version = 1
    _mock_redis(runtime, get_return="2")
    runtime._tenant_graphs[_TID] = ({}, object())

    await runtime.refresh_if_stale()

    assert runtime._tenant_graphs == {}
    assert runtime._registry_version == 2


async def test_refresh_if_stale_noop_when_version_matches(monkeypatch):
    runtime = AgentRuntime()
    runtime._registry_version = 3
    _mock_redis(runtime, get_return="3")
    runtime._tenant_graphs[_TID] = ({}, object())

    await runtime.refresh_if_stale()

    assert _TID in runtime._tenant_graphs
    assert runtime._registry_version == 3


async def test_refresh_if_stale_swallows_redis_errors(monkeypatch):
    runtime = AgentRuntime()
    runtime._registry_version = 1
    fake_redis = MagicMock()
    fake_redis.get = AsyncMock(side_effect=Exception("redis unreachable"))
    runtime._redis = fake_redis
    runtime._tenant_graphs[_TID] = ({}, object())

    await runtime.refresh_if_stale()

    assert _TID in runtime._tenant_graphs
    assert runtime._registry_version == 1


@pytest.mark.asyncio
async def test_build_graph_config_handles_agent_with_no_llm_model(session_factory):
    """Regression: llm_model is nullable with no server_default -- NULL means
    "use the code default" (see app/models/agent_settings.py). build_graph_config
    referenced DEFAULT_MODEL as a fallback without importing it, so ANY agent
    row with llm_model=None raised NameError inside the loop, and the caller
    swallowed it in a bare `except Exception`, so the entire registry silently
    ended up empty -- every agent invisible to chat, with a 200 OK on publish
    and no visible error.
    """
    from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
    from app.domains.agents.runtime.loader import build_graph_config
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="no-model-agent", name="No Model", llm_model=None))
        await session.commit()

        registry, _settings_map, _workflows = await build_graph_config(session)

    assert "no-model-agent" in registry
    assert registry["no-model-agent"].default_model == DEFAULT_MODEL


@pytest.mark.asyncio
async def test_normalize_sources_batches_slug_lookup_in_a_single_query(session_factory):
    """Regression: used to issue one query per unresolved slug (N+1). Every
    non-UUID slug must resolve via a single batched WHERE slug IN (...)
    query, however many are passed in."""
    import uuid as uuid_module

    from app.models import KnowledgeSource

    async with session_factory() as session:
        ks1 = KnowledgeSource(slug="handbook", name="Handbook", source_type="s3")
        ks2 = KnowledgeSource(slug="policies", name="Policies", source_type="s3")
        session.add_all([ks1, ks2])
        await session.commit()

        real_execute = session.execute
        call_count = 0

        async def counting_execute(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return await real_execute(*args, **kwargs)

        session.execute = counting_execute

        runtime = AgentRuntime()
        real_uuid = str(uuid_module.uuid4())
        result = await runtime._normalize_sources(
            session, ["handbook", "policies", "nonexistent-slug", real_uuid]
        )

    assert call_count == 1
    assert result is not None
    assert set(result) == {str(ks1.id), str(ks2.id)}
    assert real_uuid not in result, "A dangling UUID is not an existing source grant"


@pytest.mark.asyncio
async def test_build_graph_config_includes_workflow_name(session_factory):
    """Test that workflow name is included in the workflow dict"""
    from app.domains.agents.runtime.loader import build_graph_config
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="hr-runtime-test", name="HR", agent_type="standard"))
        session.add(AgentWorkflow(
            slug="offboarding", name="Employee Offboarding",
            enabled=True, definition={"nodes": [], "edges": []},
            assigned_agent_slugs=["hr-runtime-test"],
        ))
        await session.commit()

        _registry, _settings_map, workflows = await build_graph_config(session)

    assert workflows["hr-runtime-test"][0]["name"] == "Employee Offboarding"
