import uuid
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import delete, update

from app.core.errors import AppError
from app.domains.agents.graph import builder
from app.domains.agents.runtime.loader import build_graph_config
from app.domains.agents.services import live_access
from app.models import AgentSettings, Conversation, KnowledgeSource, Skill, ToolDefinition, User


@pytest.fixture
async def live_env(session_factory, monkeypatch):
    monkeypatch.setattr(live_access, "tenant_scoped_session", session_factory)
    async with session_factory() as db:
        user = User(email="live-test@example.test", password_hash="not-a-password")
        source = KnowledgeSource(slug="qa-source", name="QA source", source_type="s3")
        tool = ToolDefinition(slug="web_search", name="Web search", description="Search", handler_key="web_search", is_enabled=True)
        agent = AgentSettings(slug="qa", name="QA", tools=["web_search"], is_published=True, allow_uploads=True)
        db.add_all([user, source, tool, agent])
        await db.flush()
        agent.connected_sources = [str(source.id)]
        skill = Skill(name="qa-skill", description="QA", content="Keep original prices", scope="agent", agent_slug="qa")
        conversation = Conversation(user_id=user.id)
        db.add_all([skill, conversation])
        await db.commit()
        registry, cfg, _ = await build_graph_config(db)
    state = {"user_id": str(user.id), "conversation_id": str(conversation.id), "current_agent": "qa"}
    await live_access.require_live_access(state, "qa", cfg["qa"])
    return state, registry, cfg, user, source, tool, skill


@pytest.mark.parametrize("change", ["uploads", "tools", "source", "skill", "user", "visibility", "tool_scope"])
async def test_current_grants_are_rechecked_after_compilation(live_env, session_factory, change):
    state, _, cfg, user, source, tool, skill = live_env
    async with session_factory() as db:
        if change == "uploads":
            await db.execute(update(AgentSettings).where(AgentSettings.slug == "qa").values(allow_uploads=False))
        elif change == "tools":
            await db.execute(update(ToolDefinition).where(ToolDefinition.id == tool.id).values(is_enabled=False))
        elif change == "source":
            await db.execute(delete(KnowledgeSource).where(KnowledgeSource.id == source.id))
        elif change == "skill":
            await db.execute(update(Skill).where(Skill.id == skill.id).values(is_enabled=False))
        elif change == "user":
            await db.execute(update(User).where(User.id == user.id).values(is_active=False))
        elif change == "visibility":
            await db.execute(update(AgentSettings).where(AgentSettings.slug == "qa").values(visibility="admin_only"))
        else:
            await db.execute(update(ToolDefinition).where(ToolDefinition.id == tool.id).values(resource_scope={"restricted": True}))
        await db.commit()
    with pytest.raises(AppError, match="access changed"):
        await live_access.require_live_access(state, "qa", cfg["qa"])


async def test_revocation_during_model_call_stops_before_requested_tool_executes(live_env, session_factory, monkeypatch):
    state, registry, cfg, *_ = live_env
    async def respond(*args, **kwargs):
        async with session_factory() as db:
            await db.execute(update(ToolDefinition).where(ToolDefinition.slug == "web_search").values(is_enabled=False))
            await db.commit()
        return AIMessage(content="", tool_calls=[{"name": "web_search", "id": "call", "args": {"query": "policy"}}])
    class Model:
        def get_num_tokens(self, text): return len(text.encode())
        def bind_tools(self, *args, **kwargs): return self
        ainvoke = staticmethod(respond)
    monkeypatch.setattr(builder, "get_chat_model", lambda *a, **kw: Model())
    node = builder.make_agent_node(registry["qa"], registry=registry, settings_map=cfg)
    with pytest.raises(AppError, match="access changed"):
        await node({**state, "messages": [HumanMessage(content="search the web")], "mode": "quick"})


async def test_tool_batch_rechecks_before_dispatch(live_env, session_factory, monkeypatch):
    state, _, cfg, *_ = live_env
    execute = AsyncMock()
    monkeypatch.setitem(builder.TOOL_REGISTRY, "web_search", type("Tool", (), {"ainvoke": execute})())
    async with session_factory() as db:
        await db.execute(update(AgentSettings).where(AgentSettings.slug == "qa").values(tools=[]))
        await db.commit()
    node = builder.make_tools_node(cfg)
    with pytest.raises(AppError):
        await node({**state, "messages": [AIMessage(content="", tool_calls=[{"name": "web_search", "id": "call", "args": {"query": "x"}}])]})
    execute.assert_not_awaited()


async def test_conversation_moves_out_of_original_project_scope(live_env, session_factory):
    state, _, cfg, *_ = live_env
    # A fabricated snapshot cannot change authority; this checks that a state
    # bound to a different project from the live conversation is rejected.
    with pytest.raises(AppError):
        await live_access.require_live_access({**state, "_project_scope": str(uuid.uuid4())}, "qa", cfg["qa"])


async def test_runtime_guard_is_not_loaded_from_model_state():
    await live_access.require_live_access({"_live_access": {"agent": "fake"}}, "offline", {})


async def test_source_scope_change_invalidates_old_compiled_access(live_env, session_factory):
    state, _, cfg, _, source, *_ = live_env
    async with session_factory() as db:
        await db.execute(update(KnowledgeSource).where(KnowledgeSource.id == source.id).values(config={'prefix': 'restricted/'}))
        await db.commit()
    with pytest.raises(AppError):
        await live_access.require_live_access(state, 'qa', cfg['qa'])


async def test_revoked_api_key_cannot_continue_using_its_active_owner(live_env, session_factory):
    from datetime import datetime, UTC
    from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context
    from app.models import AgentApiKey

    state, _, cfg, user, *_ = live_env
    async with session_factory() as db:
        key = AgentApiKey(agent_slug='qa', name='QA', key_hash='qa-fixture', created_by=user.id)
        db.add(key)
        await db.commit()
    token = set_execution_context(ExecutionContext(actor_type='api_key', actor_id=str(key.id), user_id=str(user.id), agent_slug='qa'))
    try:
        await live_access.require_live_access(state, 'qa', cfg['qa'])
        async with session_factory() as db:
            await db.execute(update(AgentApiKey).where(AgentApiKey.id == key.id).values(revoked_at=datetime.now(UTC)))
            await db.commit()
        with pytest.raises(AppError):
            await live_access.require_live_access(state, 'qa', cfg['qa'])
    finally:
        reset_execution_context(token)


async def test_fresh_compilation_omits_disabled_tools_and_deleted_sources(live_env, session_factory):
    _, _, _, _, source, tool, *_ = live_env
    async with session_factory() as db:
        await db.execute(update(ToolDefinition).where(ToolDefinition.id == tool.id).values(is_enabled=False))
        await db.execute(delete(KnowledgeSource).where(KnowledgeSource.id == source.id))
        await db.commit()
        registry, cfg, _ = await build_graph_config(db)
    assert 'web_search' not in registry['qa'].tools
    assert 'web_search' not in cfg['qa']['selected_tools']
    assert not cfg['qa']['connected_sources']
    assert 'web_search' not in registry[builder.CHAT_AGENT_SLUG].tools
    assert 'web_search' not in cfg[builder.CHAT_AGENT_SLUG]['selected_tools']


async def test_injected_builtin_still_checks_live_tool_definitions(live_env, session_factory):
    state, _, cfg, *_ = live_env
    await live_access.require_live_access(state, builder.CHAT_AGENT_SLUG, cfg[builder.CHAT_AGENT_SLUG])
    async with session_factory() as db:
        await db.execute(update(ToolDefinition).where(ToolDefinition.slug == 'web_search').values(is_enabled=False))
        await db.commit()
    with pytest.raises(AppError):
        await live_access.require_live_access(state, builder.CHAT_AGENT_SLUG, cfg[builder.CHAT_AGENT_SLUG])
