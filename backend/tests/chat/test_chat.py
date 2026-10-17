import asyncio
import json

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents import background as background_module
from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings
from tests.conftest import DEFAULT_TEST_TENANT, seed_runtime

pytestmark = pytest.mark.asyncio

FAKE_REPLY = "Hello from the fake agent"


async def test_switching_from_deep_to_quick_resets_checkpointed_mode(
    client, auth_headers, chat_env, monkeypatch,
):
    from itertools import cycle

    def fake_chat_model(model, temperature=0.3, reasoning_effort=None):
        reply = "SATISFACTORY" if temperature == 0.1 else FAKE_REPLY
        return GenericFakeChatModel(messages=cycle([AIMessage(content=reply)]))

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    registry, _ = await chat_env.for_tenant()
    graph = graph_module.build_graph(MemorySaver(), agent_registry=registry, agent_settings={})
    seed_runtime(chat_env, registry, graph)
    resolved_modes = []
    turn_inputs = []
    real_events = graph.astream_events

    async def capture_modes(*args, **kwargs):
        turn_inputs.append(args[0])
        async for event in real_events(*args, **kwargs):
            if event.get("event") == "on_chain_end" and event.get("name") == "hr":
                resolved_modes.append(event["data"]["output"]["effective_mode"])
            yield event

    monkeypatch.setattr(graph, "astream_events", capture_modes)
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    for mode in ["deep", "quick"]:
        result = await client.post(f"/api/chat/{convo['id']}/stream", headers=auth_headers,
                                   json={"content": "Hello", "mode": mode})
        assert "event: done" in result.text
        assert "event: error" not in result.text
        await graph.aupdate_state({"configurable": {"thread_id": convo["id"]}}, {
            "memory_context": "stale private facts", "commitment_context": "stale promise",
            "recall_context": "stale exchange", "memory_pipeline_enabled": True,
            "user_profile_context": "stale account profile",
        })
    assert resolved_modes == ["deep", "quick"]
    assert turn_inputs[1]["memory_pipeline_enabled"] is False
    assert all(turn_inputs[1][key] == "" for key in ("memory_context", "commitment_context", "recall_context", "user_profile_context"))


async def test_stream_finishes_while_title_generation_is_pending(
    client, auth_headers, chat_env, monkeypatch, session_factory,
):
    from app.db.session import get_db
    from app.domains.chat.services import titles

    request_sessions = []

    async def tracked_request_db():
        async with session_factory() as session:
            request_sessions.append(session)
            try:
                yield session
            finally:
                request_sessions.remove(session)

    fastapi_app.dependency_overrides[get_db] = tracked_request_db
    _, graph = await chat_env.for_tenant()
    real_events = graph.astream_events

    async def assert_request_transaction_released(*args, **kwargs):
        assert request_sessions
        assert all(not session.in_transaction() for session in request_sessions)
        async for event in real_events(*args, **kwargs):
            yield event

    monkeypatch.setattr(graph, "astream_events", assert_request_transaction_released)
    started = asyncio.Event()
    release = asyncio.Event()
    tasks = []
    real_spawn = titles.spawn_background

    def capture_task(coro):
        task = real_spawn(coro)
        tasks.append(task)
        return task

    async def slow_title(_content):
        started.set()
        await release.wait()
        return "Vacation Policy"

    monkeypatch.setattr(titles, "spawn_background", capture_task)
    monkeypatch.setattr(titles, "generate_title", slow_title)
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    try:
        # This would deadlock until release if the stream still awaited titles.
        res = await asyncio.wait_for(client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "What is the vacation policy?"},
        ), timeout=5)
        assert started.is_set()
        assert not tasks[0].done()
        payloads = [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]
        done = next(p for p in payloads if "message_id" in p)
        assert done["title"] == "What is the vacation policy?"
        detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
        assert detail["messages"][-1]["content"] == FAKE_REPLY
        assert detail["title"] == done["title"]
    finally:
        release.set()
        await asyncio.gather(*tasks)

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assert detail["title"] == "Vacation Policy"


@pytest.fixture
async def chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return GenericFakeChatModel(messages=iter([AIMessage(content=FAKE_REPLY)]))

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    def _bind_tools(self, tools, **kwargs):
        return self
    monkeypatch.setattr(GenericFakeChatModel, "bind_tools", _bind_tools)

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="hr",
            name="HR Specialist",
            description="HR test agent",
            system_prompt="You are HR.",
            tools=["retrieve"],
            is_published=True,
        ))
        await session.commit()

    agent_registry = {
        "hr": AgentSpec(
            slug="hr",
            name="HR Specialist",
            description="HR test agent",
            system_prompt="You are HR.",
            tools=["retrieve"],
        ),
    }
    agent_settings = {
        "hr": {"model": None, "system_prompt": None, "connected_sources": None},
    }

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings))
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


@pytest.fixture
async def memory_chat_env(monkeypatch, session_factory):
    """Like chat_env, but the entry agent has memory_enabled=True end to end.

    Patches async_session_factory and get_chat_model everywhere the memory
    pre/check/post nodes resolve them at call time (they use local imports), not
    just where chat.py itself resolves them, so background persistence hits the
    in-memory test DB instead of the real one.
    """
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return GenericFakeChatModel(messages=iter([AIMessage(content=FAKE_REPLY)]))

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr("app.domains.agents.services.memory.get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    def _bind_tools(self, tools, **kwargs):
        return self
    monkeypatch.setattr(GenericFakeChatModel, "bind_tools", _bind_tools)

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="chat",
            name="Chat",
            description="Memory chat test agent",
            system_prompt="You are Chat.",
            tools=[],
            is_published=True,
            is_router=True,
            is_orchestrator=True,
            memory_enabled=True,
        ))
        await session.commit()

    agent_registry = {
        "chat": AgentSpec(
            slug="chat",
            name="Chat",
            description="Chat test agent",
            system_prompt="You are Chat.",
            tools=[],
            is_router=True,
            is_orchestrator=True,
        ),
    }
    agent_settings = {
        "chat": {
            "model": None, "system_prompt": None, "connected_sources": None,
            "memory_enabled": True,
        },
    }

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings))
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_chat_stream_with_memory_enabled_completes(client, auth_headers, memory_chat_env):
    """The memory-enabled entry point should still stream a normal response -
    the pre-node/check-node/post-node wiring shouldn't hang or break the SSE stream,
    and post-processing (memory extraction) must not block "done"."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "Hi, my name is Alex.", "agent": "chat"},
    )
    assert res.status_code == 200
    body = res.text
    assert "event: token" in body
    assert "event: done" in body
    assert FAKE_REPLY in body

    detail = (
        await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    ).json()
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant"]


async def test_chat_stream_threads_agent_message_id_into_memory_post_processing(
    client, auth_headers, memory_chat_env, monkeypatch
):
    """chat.py generates the assistant message id upfront and later persists it as
    the real Message row (see _make_stream_response). This confirms that exact id
    is what reaches memory post-processing as agent_message_id - the thing
    memories use as provenance - rather than some other/no id.

    _run_memory_post_processing itself is stubbed out here: this test is about
    the wiring (does the right id arrive), not about the extraction/persistence
    logic, which is covered directly in test_conscience_memory.py and
    test_memory_graph.py.
    """
    import asyncio


    captured: dict = {}

    async def fake_post_processing(
        agent_slug, user_id, conversation_id, last_user_msg, last_agent_msg, agent_message_id=None,
        memory_enabled=True, trace_id=None,
    ):
        captured["agent_message_id"] = agent_message_id
        captured["conversation_id"] = conversation_id

    monkeypatch.setattr(
        "app.domains.agents.graph.memory_nodes._run_memory_post_processing", fake_post_processing
    )

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "Hi, my name is Alex.", "agent": "chat"},
    )
    assert res.status_code == 200

    pending = [t for t in background_module._BACKGROUND_TASKS if not t.done()]
    if pending:
        await asyncio.gather(*pending)

    detail = (
        await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    ).json()
    assistant_message_id = next(m["id"] for m in detail["messages"] if m["role"] == "assistant")

    assert captured["agent_message_id"] == assistant_message_id
    assert captured["conversation_id"] == convo["id"]


async def test_list_agents(client, auth_headers):
    res = await client.get("/api/agents", headers=auth_headers)
    assert res.status_code == 200
    agents = res.json()
    assert isinstance(agents, list)


async def test_list_agents_includes_suggested_prompts(client, auth_headers, session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="hr", name="HR", is_published=True, visibility="all",
            suggested_prompts=["What is our PTO policy?"],
        ))
        await session.commit()

    res = await client.get("/api/agents", headers=auth_headers)
    assert res.status_code == 200
    hr = next(a for a in res.json() if a["slug"] == "hr")
    assert hr["suggested_prompts"] == ["What is our PTO policy?"]


async def test_message_status_defaults_to_success(client, auth_headers, chat_env, session_factory):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200

    import uuid as uuid_mod
    from sqlalchemy import select
    from app.models import Message

    async with session_factory() as session:
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == uuid_mod.UUID(convo["id"]), Message.role == "assistant"
            )
        )
        msg = result.scalar_one()
        assert msg.status == "success"
        assert msg.error_category is None


async def test_chat_stream_persists_messages_and_title(client, auth_headers, chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    print(f"convo : {convo}")

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={
            "content": "What is the vacation policy?"
            },
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")

    body = res.text
    print(f"body : {body}")
    assert "event: agent" in body
    assert "event: token" in body
    assert "event: done" in body

    detail = (
        await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    ).json()
    assert detail["title"] is not None
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant"]
    assert detail["messages"][1]["content"] == FAKE_REPLY
    assert detail["messages"][1]["agent_id"] == "hr"
    assert detail["messages"][1]["agent_type"] == "standard"


async def test_chat_stream_includes_has_trace_when_tracing_enabled(client, auth_headers, chat_env, monkeypatch):
    """When Langfuse is enabled, the done event and persisted assistant message
    should both flag has_trace=True. The raw Langfuse trace_url is no longer
    sent to the client at all -- it stays server-side, and viewing it goes
    through the admin-only, tenant-scoped /admin/messages/{id}/trace proxy
    instead, so a plain user fetching their own conversation can no longer see
    a live link into the (shared, un-tenant-scoped) Langfuse instance."""
    from unittest.mock import MagicMock

    fake_handler = MagicMock()
    monkeypatch.setattr(chat_module, "new_langfuse_handler", lambda trace_id=None: fake_handler)
    monkeypatch.setattr(chat_module, "trace_url_from_id", lambda trace_id: f"http://localhost:3000/trace/{trace_id}")

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200
    assert '"has_trace": true' in res.text
    assert "trace_url" not in res.text

    detail = (
        await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    ).json()
    assert detail["messages"][1]["has_trace"] is True
    assert "trace_url" not in detail["messages"][1]


async def test_chat_stream_persists_rate_limit_error(client, auth_headers, chat_env, monkeypatch, session_factory):
    import uuid as uuid_mod
    import litellm
    from unittest.mock import MagicMock
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from sqlalchemy import select
    from app.models import Message

    async def raising_agenerate(self, *args, **kwargs):
        raise litellm.exceptions.RateLimitError(
            message="rate limited", llm_provider="mistral", model="mistral-large-2512"
        )

    async def raising_astream(self, *args, **kwargs):
        raise litellm.exceptions.RateLimitError(
            message="rate limited", llm_provider="mistral", model="mistral-large-2512"
        )
        yield  # pragma: no cover - makes this an async generator

    # make_agent_node captures the chat model in a closure at graph-build time
    # (inside the chat_env fixture), so patching get_chat_model here has no
    # effect. Patch the fake model class's methods instead -- Python resolves
    # instance methods through the class at call time, so this reaches the
    # already-built instance embedded in the graph.
    monkeypatch.setattr(GenericFakeChatModel, "_agenerate", raising_agenerate)
    monkeypatch.setattr(GenericFakeChatModel, "_astream", raising_astream)

    fake_handler = MagicMock()
    monkeypatch.setattr(chat_module, "new_langfuse_handler", lambda trace_id=None: fake_handler)
    monkeypatch.setattr(chat_module, "trace_url_from_id", lambda trace_id: f"http://localhost:3000/trace/{trace_id}")

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200
    assert "event: error" in res.text
    assert '"code": "provider_unavailable"' in res.text
    assert '"retryable": true' in res.text

    async with session_factory() as session:
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == uuid_mod.UUID(convo["id"]), Message.role == "assistant"
            )
        )
        msg = result.scalar_one()
        assert msg.status == "error"
        assert msg.error_category == "provider_unavailable"
        assert msg.trace_url == f"http://localhost:3000/trace/{msg.id.hex}"


async def test_chat_stream_persists_timeout_error(client, auth_headers, chat_env, monkeypatch, session_factory):
    import uuid as uuid_mod
    import litellm
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from sqlalchemy import select
    from app.models import Message

    async def raising_agenerate(self, *args, **kwargs):
        raise litellm.exceptions.Timeout(
            message="timed out", model="mistral-large-2512", llm_provider="mistral"
        )

    async def raising_astream(self, *args, **kwargs):
        raise litellm.exceptions.Timeout(
            message="timed out", model="mistral-large-2512", llm_provider="mistral"
        )
        yield  # pragma: no cover

    monkeypatch.setattr(GenericFakeChatModel, "_agenerate", raising_agenerate)
    monkeypatch.setattr(GenericFakeChatModel, "_astream", raising_astream)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200
    assert "event: error" in res.text
    assert "took too long" in res.text

    async with session_factory() as session:
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == uuid_mod.UUID(convo["id"]), Message.role == "assistant"
            )
        )
        msg = result.scalar_one()
        assert msg.status == "error"
        assert msg.error_category == "run_timed_out"


async def test_chat_stream_persists_authentication_error(client, auth_headers, chat_env, monkeypatch, session_factory):
    """A rotated/expired key fails deterministically -- the user must not be
    told to just retry, unlike the rate-limit/timeout cases above."""
    import uuid as uuid_mod
    import litellm
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from sqlalchemy import select
    from app.models import Message

    async def raising_agenerate(self, *args, **kwargs):
        raise litellm.exceptions.AuthenticationError(
            message="invalid api key", model="mistral-large-2512", llm_provider="mistral"
        )

    async def raising_astream(self, *args, **kwargs):
        raise litellm.exceptions.AuthenticationError(
            message="invalid api key", model="mistral-large-2512", llm_provider="mistral"
        )
        yield

    monkeypatch.setattr(GenericFakeChatModel, "_agenerate", raising_agenerate)
    monkeypatch.setattr(GenericFakeChatModel, "_astream", raising_astream)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200
    assert "event: error" in res.text
    assert "try again" not in res.text.lower()

    async with session_factory() as session:
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == uuid_mod.UUID(convo["id"]), Message.role == "assistant"
            )
        )
        msg = result.scalar_one()
        assert msg.status == "error"
        assert msg.error_category == "provider_unavailable"


async def test_chat_stream_persists_unknown_error(client, auth_headers, chat_env, monkeypatch, session_factory):
    import uuid as uuid_mod
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from sqlalchemy import select
    from app.models import Message

    async def raising_agenerate(self, *args, **kwargs):
        raise ValueError("boom")

    async def raising_astream(self, *args, **kwargs):
        raise ValueError("boom")
        yield  # pragma: no cover

    monkeypatch.setattr(GenericFakeChatModel, "_agenerate", raising_agenerate)
    monkeypatch.setattr(GenericFakeChatModel, "_astream", raising_astream)

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )
    assert res.status_code == 200
    assert "event: error" in res.text

    async with session_factory() as session:
        result = await session.execute(
            select(Message).where(
                Message.conversation_id == uuid_mod.UUID(convo["id"]), Message.role == "assistant"
            )
        )
        msg = result.scalar_one()
        assert msg.status == "error"
        assert msg.error_category == "internal_error"


async def test_regenerate_excludes_error_messages_from_llm_context(client, auth_headers, chat_env, monkeypatch, session_factory):
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from app.models import Message
    import uuid as uuid_mod

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    error_content = "Something went wrong. Please try again."
    async with session_factory() as session:
        session.add(Message(
            id=uuid_mod.uuid4(), conversation_id=uuid_mod.UUID(convo["id"]), role="user",
            content="What is the vacation policy?",
        ))
        session.add(Message(
            id=uuid_mod.uuid4(), conversation_id=uuid_mod.UUID(convo["id"]), role="assistant",
            content=error_content, status="error", error_category="internal_error", agent_id="hr",
        ))
        session.add(Message(
            id=uuid_mod.uuid4(), conversation_id=uuid_mod.UUID(convo["id"]), role="user",
            content="Let's try again.",
        ))
        await session.commit()

    # make_agent_node captures the chat model in a closure at graph-build time
    # (inside the chat_env fixture), so patching get_chat_model here has no
    # effect. The actual call path for .ainvoke() goes through _astream (see
    # the error-classification tests above, which had to raise from _astream
    # to be observed) -- patch that instead of _agenerate.
    seen_messages = []
    original_astream = GenericFakeChatModel._astream

    async def capturing_astream(self, messages, *args, **kwargs):
        seen_messages.extend(messages)
        async for chunk in original_astream(self, messages, *args, **kwargs):
            yield chunk

    monkeypatch.setattr(GenericFakeChatModel, "_astream", capturing_astream)

    res = await client.post(
        f"/api/chat/{convo['id']}/regenerate",
        headers=auth_headers,
        json={"mode": "auto"},
    )
    assert res.status_code == 200
    assert not any(getattr(m, "content", None) == error_content for m in seen_messages)


async def test_chat_rejects_unknown_agent(client, auth_headers, chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "hi", "agent": "nonexistent"},
    )
    assert res.status_code == 400


async def test_chat_foreign_conversation_404(client, auth_headers, chat_env, create_test_user):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    other = await create_test_user("intruder@example.com", "password123")
    from app.core.security import create_access_token
    token = create_access_token(other.id, other.role, other.tenant_id)
    other_headers = {"Authorization": f"Bearer {token}"}

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=other_headers,
        json={"content": "hi"},
    )
    assert res.status_code == 404


async def test_router_respects_forced_agent(monkeypatch):
    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "general": AgentSpec(slug="general", name="General", description="General", tools=[]),
        "hr": AgentSpec(slug="hr", name="HR", description="HR", tools=[]),
    }
    node = make_router_node(registry, routes_map={"general": ["hr"]}, orchestrator_slugs={"general"}, default_agent="general")
    state = {
        "messages": [],
        "current_agent": "general",
        "orchestrator_agent": "general",
        "forced_agent": "hr",
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "hr"


async def test_router_routes_at_mention():
    from langchain_core.messages import HumanMessage

    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "general": AgentSpec(slug="general", name="General", description="General", tools=[]),
        "it": AgentSpec(slug="it", name="IT", description="IT", tools=[]),
    }
    node = make_router_node(registry, routes_map={"general": ["it"]}, orchestrator_slugs={"general"}, default_agent="general")
    state = {
        "messages": [HumanMessage(content="My laptop is broken @it")],
        "current_agent": "general",
        "orchestrator_agent": "general",
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "it"


async def test_non_orchestrator_stays_fixed():
    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "hr": AgentSpec(slug="hr", name="HR", description="HR", tools=[]),
    }

    node = make_router_node(registry, routes_map={}, orchestrator_slugs=set(), default_agent="hr")
    state = {
        "messages": [],
        "current_agent": "hr",
        "orchestrator_agent": "hr",
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "hr"


async def test_router_restricts_to_orchestrator_routes(monkeypatch):
    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "general": AgentSpec(slug="general", name="General", description="General", tools=[]),
        "hr": AgentSpec(slug="hr", name="HR", description="HR", tools=[]),
        "it": AgentSpec(slug="it", name="IT", description="IT", tools=[]),
    }

    captured_registry = {}

    async def fake_llm_route(user_msg, current_agent, registry):
        captured_registry["slugs"] = list(registry.keys())
        return "hr"

    monkeypatch.setattr("app.domains.agents.graph.builder._llm_route", fake_llm_route)

    node = make_router_node(registry, routes_map={"general": ["hr"]}, orchestrator_slugs={"general"}, default_agent="general")
    state = {
        "messages": [],
        "current_agent": "general",
        "orchestrator_agent": "general",
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "hr"
    assert captured_registry["slugs"] == ["hr", "it", "general"]


async def test_orchestrator_empty_routes_only_routes_to_self(monkeypatch):
    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "general": AgentSpec(slug="general", name="General", description="General", tools=[], is_orchestrator=True, routes_to=[]),
        "hr": AgentSpec(slug="hr", name="HR", description="HR", tools=[]),
    }

    async def fake_llm_route(user_msg, current_agent, registry):
        return "hr"

    monkeypatch.setattr("app.domains.agents.graph.builder._llm_route", fake_llm_route)

    node = make_router_node(registry, routes_map={"general": []}, orchestrator_slugs={"general"}, default_agent="general")
    state = {
        "messages": [],
        "current_agent": "general",
        "orchestrator_agent": "general",
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "hr"


async def test_non_orchestrator_stays_fixed_despite_cross_domain_message(monkeypatch):
    from app.domains.agents.graph.builder import make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "it": AgentSpec(slug="it", name="IT", description="IT", tools=[]),
        "finance": AgentSpec(slug="finance", name="Finance", description="Finance", tools=[]),
    }

    async def fake_llm_route(user_msg, current_agent, registry):
        return "finance"

    monkeypatch.setattr("app.domains.agents.graph.builder._llm_route", fake_llm_route)

    node = make_router_node(registry, routes_map={}, orchestrator_slugs=set(), default_agent="it")
    state = {
        "messages": [],
        "current_agent": "it",
        "orchestrator_agent": "it",
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)
    assert result["current_agent"] == "it"


async def test_router_skips_llm_call_when_registry_has_single_candidate(monkeypatch):
    """A "chat"-orchestrator with no other registered agents has nowhere to route to -
    the LLM classification call is pure waste (and pure exposure to the provider's
    rate limits) in that case, so it must be skipped entirely."""
    from langchain_core.messages import HumanMessage

    from app.domains.agents.graph.builder import CHAT_AGENT_SLUG, make_router_node
    from app.domains.agents.runtime.registry import AgentSpec

    called = False

    async def fake_llm_route(user_msg, current_agent, registry):
        nonlocal called
        called = True
        return CHAT_AGENT_SLUG

    monkeypatch.setattr("app.domains.agents.graph.builder._llm_route", fake_llm_route)

    registry = {
        CHAT_AGENT_SLUG: AgentSpec(slug=CHAT_AGENT_SLUG, name="Chat", description="Chat", tools=[]),
    }
    node = make_router_node(
        registry, routes_map={}, orchestrator_slugs={CHAT_AGENT_SLUG}, default_agent=CHAT_AGENT_SLUG
    )
    state = {
        "messages": [HumanMessage(content="hi")],
        "current_agent": CHAT_AGENT_SLUG,
        "orchestrator_agent": CHAT_AGENT_SLUG,
        "forced_agent": None,
        "sources": None,
        "mode": None,
    }
    result = await node(state)

    assert result["current_agent"] == CHAT_AGENT_SLUG
    assert called is False


async def test_chat_denies_an_agent_in_the_registry_with_no_settings_row(
    client, auth_headers, chat_env, monkeypatch,
):
    """A registry entry with no agent_settings row must be denied, not allowed.

    The visibility guard used to read `agent_row and not agent_visible(...)`,
    so a slug whose tenant-scoped row lookup came back None skipped the check
    entirely and the turn ran. The row is the only thing carrying is_published,
    visibility and allowed_users, so "no row" cannot mean "permitted".
    """
    tenant_registry, _ = fastapi_app.state.runtime._tenant_graphs[DEFAULT_TEST_TENANT]
    tenant_registry["ghost"] = AgentSpec(
        slug="ghost", name="Ghost", description="No settings row backs this.",
        system_prompt="You are Ghost.", tools=[],
    )

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "hello", "agent": "ghost"},
    )
    assert res.status_code == 403, res.text


async def test_chat_still_allows_the_builtin_chat_agent_with_no_settings_row(
    client, auth_headers, chat_env,
):
    """The one legitimate "no row" case: AgentRuntime injects the built-in chat
    agent into every tenant's registry (get_builtin_chat_spec) without a backing
    row, so a tenant that never customised it has nothing to look up. Denying on
    a missing row must not take that path down with it."""
    from app.domains.agents.graph.builder import CHAT_AGENT_SLUG, get_builtin_chat_spec

    tenant_registry, _ = fastapi_app.state.runtime._tenant_graphs[DEFAULT_TEST_TENANT]
    tenant_registry[CHAT_AGENT_SLUG] = get_builtin_chat_spec()

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "hello", "agent": CHAT_AGENT_SLUG},
    )
    assert res.status_code != 403, res.text


async def test_message_cost_returns_only_owned_assistant_usage(
    client, auth_headers, session_factory, create_test_user,
):
    import uuid

    from app.core.security import create_access_token
    from app.models import Conversation, Message, TokenUsage

    conversation = (await client.post("/api/conversations", headers=auth_headers)).json()
    conversation_id = uuid.UUID(conversation["id"])
    message_id = uuid.uuid4()
    async with session_factory() as session:
        conversation_row = await session.get(Conversation, conversation_id)
        session.add(Message(
            id=message_id,
            tenant_id=conversation_row.tenant_id,
            conversation_id=conversation_id,
            role="assistant",
            content="Answer",
            agent_id="hr",
        ))
        session.add_all([
            TokenUsage(
                tenant_id=conversation_row.tenant_id,
                user_id=conversation_row.user_id,
                agent_slug="hr",
                conversation_id=conversation_id,
                message_id=message_id,
                operation="agent_completion",
                provider="openai",
                model="gpt-5.6-luna",
                input_tokens=100,
                output_tokens=50,
                total_tokens=150,
                estimated_cost_usd=0.001,
                provider_cost_eur=0.00092,
                billed_cost_eur=0.00184,
                billing_class="managed",
                cost_status="priced",
            ),
            TokenUsage(
                tenant_id=conversation_row.tenant_id,
                user_id=conversation_row.user_id,
                agent_slug="hr",
                conversation_id=conversation_id,
                message_id=message_id,
                operation="memory_extraction",
                provider="unknown",
                model="unknown/memory-model",
                input_tokens=20,
                output_tokens=5,
                total_tokens=25,
                estimated_cost_usd=None,
                provider_cost_eur=None,
                billed_cost_eur=None,
                billing_class="unpriced",
                cost_status="unpriced",
            ),
        ])
        await session.commit()

    response = await client.get(
        f"/api/chat/{conversation_id}/messages/{message_id}/cost",
        headers=auth_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["has_usage_records"] is True
    assert body["billed_cost_eur"] == pytest.approx(0.00184)
    assert body["billed_credits"] == pytest.approx(0.184)
    assert body["unpriced_operation_count"] == 1
    assert {call["operation"] for call in body["calls"]} == {"agent_completion", "memory_extraction"}
    assert next(call for call in body["calls"] if call["model"] == "gpt-5.6-luna")["model_name"] == "GPT-5.6 Luna"
    for call in body["calls"]:
        assert "provider_cost_usd" not in call
        assert "provider_cost_eur" not in call

    other = await create_test_user("cost-viewer@example.com", "password123")
    other_token = create_access_token(other.id, other.role, other.tenant_id)
    foreign_response = await client.get(
        f"/api/chat/{conversation_id}/messages/{message_id}/cost",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert foreign_response.status_code == 404
