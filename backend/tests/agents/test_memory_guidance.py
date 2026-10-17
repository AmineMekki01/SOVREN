"""Memory guides a request without extra quick-mode calls or wider access."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.graph import builder
from app.domains.agents.graph.memory_nodes import make_memory_pre_node
from app.domains.agents.memory_context import format_user_profile, search_memory_context
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.services import memory as service


@pytest.mark.parametrize(("query", "expected"), [
    ("What is the vacation policy?", False),
    ("Do you remember how we fixed the pod?", True),
    ("What did we decide about Kubernetes?", True),
    ("How did we solve the deployment issue?", True),
    ("Tu te souviens de notre discussion ?", True),
    ("Vous vous rappelez notre discussion ?", True),
    ("Notre dernière conversation sur Python", True),
    ("Can we revisit the earlier issue?", None),
    ("Remember to check the documentation", None),
    ("", False),
])
def test_recall_heuristics(query, expected):
    assert service.detect_recall_intent(query) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["What is Python?", "What did we decide about Python?", "Can we revisit the earlier issue?"])
async def test_quick_recall_never_calls_a_model(monkeypatch, query):
    model = MagicMock()
    monkeypatch.setattr(service, "get_chat_model", model)
    await service.is_recall_query(query, allow_model=False)
    model.assert_not_called()


@pytest.mark.asyncio
async def test_ambiguous_recall_can_use_model_outside_quick(monkeypatch):
    llm = MagicMock(ainvoke=AsyncMock(return_value=SimpleNamespace(content='{"is_recall_query": true}')))
    monkeypatch.setattr(service, "get_chat_model", MagicMock(return_value=llm))
    monkeypatch.setattr(service, "resolve_internal_model", AsyncMock(return_value="mistral-small-2603"))
    assert await service.is_recall_query("Can we revisit the earlier issue?")
    llm.ainvoke.assert_awaited_once()


def test_account_profile_is_small_and_does_not_infer_ui_language():
    context = format_user_profile(SimpleNamespace(first_name="Amin", last_name=None, occupation="Engineer", preferred_language="fr"))
    assert "Amin" in context and "Engineer" in context
    assert "preferred_language" not in context
    assert "Explicit user instructions take precedence" in context
    assert format_user_profile(SimpleNamespace()) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "disabled", "enabled"), [(None, False, True), ("user", True, True), ("user", False, False)])
async def test_pre_node_clears_stale_context_when_unavailable(user_id, disabled, enabled):
    result = await make_memory_pre_node("it", enabled)({
        "messages": [], "user_id": user_id, "memory_disabled": disabled,
        "memory_context": "previous private facts", "recall_context": "old exchange",
        "commitment_context": "old commitment", "user_profile_context": "old user",
    })
    assert all(result[key] == "" for key in ("memory_context", "recall_context", "commitment_context", "user_profile_context"))


@pytest.mark.asyncio
@pytest.mark.parametrize("disabled", [False, True])
async def test_router_gets_profile_without_widening_allowed_agents(monkeypatch, disabled):
    registry = {
        "general": AgentSpec(slug="general", name="General", description="Router", is_orchestrator=True),
        "it": AgentSpec(slug="it", name="IT", description="IT support"),
        "finance": AgentSpec(slug="finance", name="Finance", description="Finance"),
    }
    route = AsyncMock(return_value="finance")
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"general"})({
        "messages": [HumanMessage(content="Help me with my work")], "current_agent": "general",
        "user_allowed_slugs": ["general", "it"], "user_profile_context": "Occupation: engineer",
        "memory_disabled": disabled,
    })
    assert set(route.call_args.args[2]) == {"general", "it"}
    assert result["current_agent"] == "general"
    assert route.call_args.kwargs == ({} if disabled else {"profile_context": "Occupation: engineer"})


@pytest.mark.asyncio
async def test_rewrite_keeps_guidance_within_checked_request(monkeypatch):
    llm = MagicMock(ainvoke=AsyncMock(return_value=SimpleNamespace(content="deployment Python 3.12")))
    monkeypatch.setattr(builder, "get_chat_model", MagicMock(return_value=llm))
    await builder._expand_query("Help fix my deployment", model="mistral-small-2603", memory_context="Uses Python 3.12\n" + "x" * 5000)
    prompt = llm.ainvoke.call_args.args[0][0].content
    assert "Uses Python 3.12" in prompt
    assert "current request wins" in prompt
    assert "x" * 5000 in prompt
    assert 0 < llm.ainvoke.call_args.kwargs["max_tokens"] <= 2048


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "enabled", "disabled", "guided"), [("mid", True, False, True), ("mid", False, False, False), ("mid", True, True, False), ("quick", True, False, False)])
async def test_search_guidance_keeps_source_permissions_and_quick_skip(monkeypatch, mode, enabled, disabled, guided):
    expand = AsyncMock(return_value="Python deployment")
    retrieve = AsyncMock(return_value=("Answer", []))
    monkeypatch.setattr(builder, "_expand_query", expand)
    monkeypatch.setattr(builder, "_retrieve_and_format", retrieve)
    await builder.make_tools_node({"it": {"connected_sources": ["it-docs"], "memory_enabled": enabled}})({
        "messages": [AIMessage(content="", tool_calls=[{"name": "retrieve", "id": "search", "args": {"query": "Help fix my deployment", "source_ids": ["private-finance"]}}])],
        "current_agent": "it", "mode": mode, "memory_pipeline_enabled": True,
        "memory_context": "Uses Python", "memory_disabled": disabled,
    })
    assert retrieve.call_args.kwargs["source_ids"] == ["it-docs"]
    if mode == "quick":
        expand.assert_not_called()
    else:
        assert expand.call_args.kwargs == ({"memory_context": "Uses Python"} if guided else {})


def test_search_context_is_bounded_and_respects_disable():
    assert search_memory_context({"memory_pipeline_enabled": True, "memory_context": "x" * 5000}) == "x" * 2400
    assert search_memory_context({"memory_pipeline_enabled": True, "memory_disabled": True, "memory_context": "private"}) == ""


@pytest.mark.asyncio
async def test_sql_fallback_filters_unrelated_superseded_and_other_scopes(session_factory, create_test_user):
    user = await create_test_user("memoryguidance@example.com", "pass123")
    other = await create_test_user("memoryguidanceother@example.com", "pass123")
    async with session_factory() as session:
        relevant = await service.create_memory(session, user.id, "it", "fact", "Uses Python 3.12", .5, [])
        unrelated = await service.create_memory(session, user.id, "it", "fact", "Works in finance", .99, [])
        preference = await service.create_memory(session, user.id, "it", "preference", "Prefers concise answers", .8, ["communication"])
        past = await service.create_memory(session, user.id, "it", "fact", "Used Python 2.7", .9, [])
        past.status = "superseded"
        await service.create_memory(session, other.id, "it", "fact", "Python secret other user", 1, [])
        await service.create_memory(session, user.id, "finance", "fact", "Python secret other agent", 1, [])
        await session.commit()
        results = await service.retrieve_memories_sql(session, user.id, "it", "How to deploy Python?")
        assert {m.id for m in results} == {relevant.id, preference.id}
        recall = await service.retrieve_memories_sql(session, user.id, "it", "What did we use for Python previously?")
        assert past.id in {m.id for m in recall}
        assert unrelated.id not in {m.id for m in recall}


@pytest.mark.asyncio
async def test_qdrant_threshold_scope_status_and_order(monkeypatch, session_factory, create_test_user):
    user = await create_test_user("memoryvector@example.com", "pass123")
    other = await create_test_user("memoryvectorother@example.com", "pass123")
    async with session_factory() as session:
        records = []
        for owner, slug, status in [(user, "it", "open"), (user, "it", "open"), (user, "it", "superseded"), (other, "it", "open"), (user, "finance", "open"), (user, "it", "open")]:
            record = await service.create_memory(session, owner.id, slug, "fact", "Uses Python", .8, [])
            record.status = status
            record.qdrant_point_id = str(record.id)
            records.append(record)
        await session.commit()
        scores = [.8, .7, .9, .9, .9, .1]
        client = SimpleNamespace(search=AsyncMock(return_value=[SimpleNamespace(id=m.id, score=s) for m, s in zip(records, scores)]))
        monkeypatch.setattr(service, "_get_qdrant", lambda: client)
        monkeypatch.setattr(service, "_get_embeddings", lambda: SimpleNamespace(aembed_query=AsyncMock(return_value=[0.0])))
        results = await service.retrieve_memories_qdrant(session, user.id, "it", "Python deployment")
        assert [m.id for m in results] == [records[0].id, records[1].id]
        assert client.search.call_args.kwargs["score_threshold"] == service.MEMORY_SEARCH_SCORE_THRESHOLD


@pytest.mark.asyncio
async def test_pre_skips_detection_without_a_hydratable_exchange(monkeypatch, session_factory, create_test_user):
    user = await create_test_user("memorynoclassify@example.com", "pass123")
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    detect = AsyncMock()
    monkeypatch.setattr(service, "is_recall_query", detect)
    await make_memory_pre_node("it")({
        "messages": [HumanMessage(content="Can we revisit the earlier issue?")],
        "user_id": user.id, "mode": "mid",
    })
    detect.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["quick", "auto"])
async def test_pre_uses_effective_quick_mode_for_detection(monkeypatch, session_factory, create_test_user, mode):
    from app.models import Conversation, Message

    user = await create_test_user("memoryquickpre@example.com", "pass123")
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    async with session_factory() as session:
        conversation = Conversation(user_id=user.id)
        session.add(conversation)
        await session.flush()
        source = Message(conversation_id=conversation.id, role="assistant", content="We use Python")
        session.add(source)
        await session.flush()
        await service.create_memory(session, user.id, "it", "fact", "Uses Python", .8, [], conversation_id=conversation.id, source_message_id=source.id)
        await session.commit()
    detect = AsyncMock(return_value=False)
    monkeypatch.setattr(service, "is_recall_query", detect)
    await make_memory_pre_node("it")({
        "messages": [HumanMessage(content="Python?")], "user_id": user.id, "mode": mode,
    })
    detect.assert_awaited_once_with("Python?", allow_model=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("mismatch", ["conversation", "owner"])
async def test_hydration_rejects_mismatched_provenance(session_factory, create_test_user, mismatch):
    from app.models import Conversation, Message

    user = await create_test_user("memoryprovenance@example.com", "pass123")
    other = await create_test_user("memoryprovenanceother@example.com", "pass123")
    async with session_factory() as session:
        own = Conversation(user_id=user.id)
        foreign = Conversation(user_id=other.id)
        session.add_all([own, foreign])
        await session.flush()
        source = Message(conversation_id=foreign.id, role="assistant", content="Private reply")
        session.add(source)
        await session.flush()
        record = await service.create_memory(session, user.id, "it", "fact", "Python", .8, [], conversation_id=own.id if mismatch == "conversation" else foreign.id, source_message_id=source.id)
        await session.commit()
        assert await service.hydrate_source_exchange(session, record) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [False, True])
async def test_agent_memory_available_before_first_tool_choice(monkeypatch, enabled):
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=AIMessage(content="", tool_calls=[{
        "name": "retrieve", "id": "search", "args": {"query": "Python deployment"},
    }]))
    llm.bind_tools.return_value = llm
    llm.get_num_tokens.side_effect = lambda text: len(text.split())
    llm.get_num_tokens_from_messages.side_effect = lambda messages: sum(len(str(m.content).split()) for m in messages)
    monkeypatch.setattr(builder, "get_chat_model", lambda *args, **kwargs: llm)
    spec = AgentSpec(slug="it", name="IT", description="IT support", tools=["retrieve"])
    await builder.make_agent_node(spec, registry={"it": spec}, settings_map={"it": {"memory_enabled": enabled}})({
        "messages": [HumanMessage(content="Help me deploy this")], "mode": "quick",
        "memory_pipeline_enabled": True, "memory_context": "Uses Python 3.12",
        "user_profile_context": "Occupation: engineer",
    })
    prompt = llm.ainvoke.call_args.args[0][0].content
    assert ("Uses Python 3.12" in prompt) is enabled
    assert ("Occupation: engineer" in prompt) is enabled
    llm.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("resume", [None, "Focus on Europe"])
async def test_research_planning_receives_scoped_background(monkeypatch, resume):
    from app.domains.agents.specialties import deep_research as research

    captured = {}

    async def events(state, *args, **kwargs):
        captured["state"] = state
        if False:
            yield {}

    async def report(*args):
        yield "Report"

    graph = SimpleNamespace(astream_events=events, aget_state=AsyncMock(return_value=SimpleNamespace(values={})))
    monkeypatch.setattr(research, "build_deep_research_graph", lambda *args, **kwargs: graph)
    monkeypatch.setattr(research, "_stream_final_report", report)
    structured = SimpleNamespace(ainvoke=AsyncMock(return_value={
        "raw": AIMessage(content="{}"), "parsing_error": None,
        "parsed": SimpleNamespace(need_clarification=False, verification="Proceed"),
    }))
    model = SimpleNamespace(with_structured_output=lambda *args, **kwargs: structured)
    monkeypatch.setattr(research, "get_chat_model", lambda *args, **kwargs: model)
    result = [event async for event in research.run_deep_research(
        "Research deployment options", research.DeepResearchConfig(), "research-guidance",
        resume_answer=resume, memory_context="Uses Python 3.12",
    )]
    assert result[-1] == {"type": "report", "content": "Report"}
    messages = captured["state"]["messages"]
    assert messages[0].type == "system"
    assert "Uses Python 3.12" in messages[0].content
    assert messages[1].content == "Research deployment options"
    if not resume:
        assert "Uses Python 3.12" in structured.ainvoke.call_args.args[0][0].content
