"""End-to-end: a data_analysis agent's execute_code call produces a chart,
which must show up as an SSE 'chart' event and on the persisted Message."""
import json
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import seed_runtime
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver
from pydantic import PrivateAttr

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings

pytestmark = pytest.mark.asyncio

FAKE_CHART = {"data": [], "layout": {"title": "Revenue"}}
FAKE_FINAL_REPLY = "Here you go: ![Revenue](chart:revenue)"


class ScriptedChatModel(BaseChatModel):
    """A minimal fake chat model that returns pre-scripted responses in
    order, bypassing GenericFakeChatModel's token-streaming reconstruction --
    that path chokes on an empty-content, tool-calls-only AIMessage (it
    yields zero chunks for the empty content, then fails to rebuild a
    ChatResult from an empty chunk stream)."""

    responses: list

    _call_count: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _next_message(self) -> AIMessage:
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        return self.responses[idx]

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])


async def test_explicit_visual_requests_activate_the_visual_delivery_contract():
    assert graph_module._requests_visuals("Build a dashboard with charts and graphs")
    assert graph_module._requests_visuals("Fais des graphiques mensuels")
    assert not graph_module._requests_visuals("Summarise the monthly revenue")


async def test_saved_charts_missing_from_model_text_are_appended_with_clear_headings():
    content = chat_module._append_unreferenced_charts(
        "## Key takeaways\nRevenue grew.",
        {
            "monthly_revenue": {"layout": {"title": {"text": "Monthly revenue"}}},
            "segment_mix": {"layout": {"title": "Revenue by segment"}},
        },
    )
    assert "## Charts" in content
    assert "### Monthly revenue" in content
    assert "![Monthly revenue](chart:monthly_revenue)" in content
    assert "![Revenue by segment](chart:segment_mix)" in content


@pytest.fixture
async def data_analysis_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr("app.domains.chat.services.titles.generate_title", AsyncMock(return_value="Analysis test"))

    # First LLM turn emits a tool call for execute_code; second turn (after
    # the tool result comes back) emits the final answer referencing the chart.
    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{
            "name": "execute_code",
            "args": {"code": "print('chart made')", "task": "Chart total revenue by month"},
            "id": "call_1",
        }],
    )
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    def fake_chat_model(model: str, temperature: float = 0.3):
        # Extra copies of final_msg as a buffer: some graph paths (mode
        # auto-selection, history summarization, etc.) may call the model
        # more times than the minimum tool-call-then-answer round trip.
        return ScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(
            slug="data-analyst-test",
            name="Data Analyst",
            description="Data analysis test agent",
            system_prompt="You are a data analyst.",
            agent_type="data_analysis",
            tools=["execute_code"],
            allow_uploads=True,
            is_published=True,
        ))
        await session.commit()

    agent_registry = {
        "data-analyst-test": AgentSpec(
            slug="data-analyst-test",
            name="Data Analyst",
            description="Data analysis test agent",
            system_prompt="You are a data analyst.",
            tools=["execute_code"],
        ),
    }
    agent_settings = {
        "data-analyst-test": {"model": None, "system_prompt": None, "connected_sources": None},
    }

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings))
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_data_analysis_agent_streams_and_persists_chart_data(client, auth_headers, data_analysis_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    fake_sandbox_result = {"stdout": "chart made", "error": None, "charts": {"revenue": FAKE_CHART}}
    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        new=AsyncMock(return_value=fake_sandbox_result),
    ):
        res = await client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "chart the revenue", "agent": "data-analyst-test"},
        )

    assert res.status_code == 200
    body = res.text
    assert "event: chart" in body
    assert "revenue" in body
    assert '"step": "tool_call"' in body
    assert "Chart total revenue by month" in body
    updates = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    evidence = [item for item in updates if item.get("step") == "analysis_activity"]
    assert [item["status"] for item in evidence] == ["running", "completed"]
    assert {item["id"] for item in evidence} == {"analysis:call_1"}
    assert evidence[-1]["tool_input"]["code"] == "print('chart made')"
    assert evidence[-1]["output"] == "chart made"
    assert evidence[-1]["chart_ids"] == ["revenue"]
    assert "dataframe_refs" not in evidence[-1]["tool_input"]

    messages_res = await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    messages = messages_res.json()["messages"]
    assistant_messages = [m for m in messages if m["role"] == "assistant"]
    assert assistant_messages, "expected at least one assistant message"
    assert assistant_messages[-1]["chart_data"] == {"revenue": FAKE_CHART}
    saved_evidence = [row["activity"] for row in assistant_messages[-1]["tool_calls_log"]
                      if row.get("activity", {}).get("step") == "analysis_activity"]
    assert len(saved_evidence) == 1
    assert saved_evidence[0]["id"] == "analysis:call_1"
    assert saved_evidence[0]["output"] == "chart made"


async def test_followup_turn_still_sees_the_conversations_spreadsheets(
    client, auth_headers, data_analysis_env, session_factory
):
    """Regression: pending_attachments was built only from this request's
    attachment_ids, so any follow-up message ("now chart it") arrived with no
    dataframe_refs. The agent then truthfully reported it had no data and
    asked the user to upload the file again, while the UI still listed the
    file as a source."""
    import uuid as _uuid

    from app.models import ChatAttachment

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    from sqlalchemy import select as _select

    from app.models import Conversation

    async with session_factory() as session:
        owner_id = (await session.scalars(
            _select(Conversation.user_id).where(Conversation.id == _uuid.UUID(convo["id"]))
        )).one()
        session.add(ChatAttachment(
            id=_uuid.uuid4(),
            conversation_id=_uuid.UUID(convo["id"]),
            user_id=owner_id,
            filename="orders.csv",
            mime_type="text/csv",
            s3_bucket="uploads",
            s3_key="tenant/orders.csv",
        ))
        await session.commit()

    seen: dict = {}

    async def capture(code, dataframe_refs, timeout_seconds=30):
        seen["refs"] = dataframe_refs
        return {"stdout": "ok", "error": None, "charts": {}}

    with patch("app.domains.agents.tools.analysis.call_sandbox", new=capture), patch(
        "app.domains.agents.graph.builder.resolve_s3_upload_client", new=AsyncMock(return_value=object())
    ), patch(
        "app.domains.agents.graph.builder.presigned_get_url", new=lambda c, b, k: f"https://get/{b}/{k}"
    ), patch(
        "app.domains.agents.graph.builder.presigned_put_url", new=lambda c, b, k: f"https://put/{b}/{k}"
    ):
        res = await client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "now chart it", "agent": "data-analyst-test"},
        )

    assert res.status_code == 200
    assert seen.get("refs"), "follow-up turn reached the sandbox with no dataframe_refs"
    assert [r["name"] for r in seen["refs"]] == ["df_1"]
    assert [r["display_name"] for r in seen["refs"]] == ["orders.csv"]


async def test_regenerate_passes_the_conversations_spreadsheets(
    client, auth_headers, data_analysis_env, session_factory, monkeypatch
):
    """Same root cause as the follow-up case, through a different door:
    regenerate never passed pending_attachments at all, so regenerating an
    analysis silently lost the dataframes. Asserted on the kwargs handed to
    _make_stream_response rather than end-to-end, because the scripted model
    is exhausted by the first turn and emits no second tool call."""
    import uuid as _uuid

    from sqlalchemy import select as _select

    from app.models import ChatAttachment, Conversation

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    async with session_factory() as session:
        owner_id = (await session.scalars(
            _select(Conversation.user_id).where(Conversation.id == _uuid.UUID(convo["id"]))
        )).one()
        session.add(ChatAttachment(
            id=_uuid.uuid4(), conversation_id=_uuid.UUID(convo["id"]), user_id=owner_id,
            filename="orders.csv", mime_type="text/csv",
            s3_bucket="uploads", s3_key="tenant/orders.csv",
        ))
        await session.commit()

    with patch("app.domains.agents.tools.analysis.call_sandbox", new=AsyncMock(
        return_value={"stdout": "ok", "error": None, "charts": {}}
    )):
        await client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "analyse it", "agent": "data-analyst-test"},
        )

    captured: dict = {}
    real = chat_module._make_stream_response

    def spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(chat_module, "_make_stream_response", spy)

    res = await client.post(
        f"/api/chat/{convo['id']}/regenerate",
        headers=auth_headers,
        json={"agent": "data-analyst-test", "mode": "auto"},
    )
    assert res.status_code == 200, res.text
    refs = captured.get("pending_attachments")
    assert refs, "regenerate did not pass the conversation's spreadsheets"
    assert [r["filename"] for r in refs] == ["orders.csv"]


async def test_prompt_names_the_exact_dataframe_keys(
    client, auth_headers, data_analysis_env, session_factory, monkeypatch
):
    """Multiple uploads use generated dataframe IDs, never user filenames.

    Displaying the generated access pattern prevents the model from guessing
    and prevents an untrusted filename from becoming a filesystem key.
    """
    import uuid as _uuid
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select as _select

    from app.models import ChatAttachment, Conversation

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    async with session_factory() as session:
        owner_id = (await session.scalars(
            _select(Conversation.user_id).where(Conversation.id == _uuid.UUID(convo["id"]))
        )).one()
        for index, fname in enumerate(("customers.csv", "orders.csv")):
            session.add(ChatAttachment(
                id=_uuid.uuid4(), conversation_id=_uuid.UUID(convo["id"]), user_id=owner_id,
                filename=fname, mime_type="text/csv",
                s3_bucket="uploads", s3_key=f"tenant/{fname}",
                created_at=datetime.now(UTC) + timedelta(seconds=index),
            ))
        await session.commit()

    monkeypatch.setattr(
        graph_module, "run_schema_inspect",
        AsyncMock(return_value="--- customers.csv ---\nrows: 250\n--- orders.csv ---\nrows: 1408"),
    )

    # The shared fixture leaves agent_type unset, which graph.py resolves to
    # "standard" -- the schema block only runs for a real data_analysis agent.
    registry = {
        "data-analyst-test": AgentSpec(
            slug="data-analyst-test", name="Data Analyst", description="d",
            system_prompt="You are a data analyst.", tools=["execute_code"],
            agent_type="data_analysis",
        ),
    }
    settings_map = {"data-analyst-test": {
        "model": None, "system_prompt": None, "connected_sources": None,
        "agent_type": "data_analysis",
    }}
    seed_runtime(fastapi_app.state.runtime, registry, graph_module.build_graph(
        MemorySaver(), agent_registry=registry, agent_settings=settings_map
    ))

    prompts: list[str] = []
    real_generate = ScriptedChatModel._agenerate

    async def capture(self, messages, stop=None, run_manager=None, **kwargs):
        prompts.extend(getattr(m, "content", "") for m in messages)
        return await real_generate(self, messages, stop=stop, run_manager=run_manager, **kwargs)

    monkeypatch.setattr(ScriptedChatModel, "_agenerate", capture)

    with patch("app.domains.agents.tools.analysis.call_sandbox", new=AsyncMock(
        return_value={"stdout": "ok", "error": None, "charts": {}}
    )):
        res = await client.post(
            f"/api/chat/{convo['id']}/stream",
            headers=auth_headers,
            json={"content": "Create separate charts for these datasets", "agent": "data-analyst-test"},
        )
    assert res.status_code == 200

    system_text = "\n".join(prompts)
    assert 'dataframes["df_1"] (customers.csv)' in system_text
    assert 'dataframes["df_2"] (orders.csv)' in system_text
    assert "## Required visual deliverables" in system_text


@pytest.fixture
async def routed_analysis_env(data_analysis_env, monkeypatch, session_factory):
    """Real analyst node and sandbox dispatch, entered through the Chat router."""
    from dataclasses import replace
    from types import SimpleNamespace

    analyst = "data-analyst-test"
    registry, _ = await data_analysis_env.for_tenant()
    registry = {
        "chat": AgentSpec(slug="chat", name="Chat", description="General router", is_router=True),
        analyst: replace(registry[analyst], agent_type="data_analysis"),
    }
    async with session_factory() as session:
        session.add(AgentSettings(
            slug="chat", name="Chat", description="General router", is_router=True,
            is_published=True, allow_uploads=True, tools=[],
        ))
        await session.commit()

    tool_call = AIMessage(content="", tool_calls=[{
        "name": "execute_code", "id": "chart-files",
        "args": {"code": "print(sorted(dataframes))", "task": "Chart the uploaded datasets"},
    }])

    class FreshScriptedChatModel(ScriptedChatModel):
        def _next_message(self):
            message = super()._next_message().model_copy(deep=True, update={"id": None})
            for call in message.tool_calls:
                call["id"] = f"chart-files-{self._call_count}"
            return message

    def model(*args, **kwargs):
        return FreshScriptedChatModel(responses=[tool_call, AIMessage(content=FAKE_FINAL_REPLY)] * 10)

    monkeypatch.setattr(graph_module, "get_chat_model", model)
    route = AsyncMock(return_value=analyst)
    monkeypatch.setattr(graph_module, "_llm_route", route)
    monkeypatch.setattr(graph_module, "_orchestrator_delegate", AsyncMock(return_value="SYNTHESIZE"))
    original_node = graph_module.make_agent_node

    def make_node(spec, **kwargs):
        if spec.slug != "chat":
            return original_node(spec, **kwargs)

        async def synthesize(state):
            return {
                "messages": [AIMessage(content=state["response_text"])],
                "response_text": state["response_text"],
                "step_count": state.get("step_count", 0) + 1,
            }

        return synthesize

    monkeypatch.setattr(graph_module, "make_agent_node", make_node)
    monkeypatch.setattr(graph_module, "resolve_s3_upload_client", AsyncMock(return_value=object()))
    monkeypatch.setattr(graph_module, "presigned_get_url", lambda client, bucket, key: f"https://get/{bucket}/{key}")
    monkeypatch.setattr(graph_module, "presigned_put_url", lambda client, bucket, key: f"https://put/{bucket}/{key}")
    inspect = AsyncMock(return_value={"stdout": "Three datasets loaded.", "error": None, "charts": {}})
    execute = AsyncMock(return_value={"stdout": "Chart made.", "error": None, "charts": {"revenue": FAKE_CHART}})
    monkeypatch.setattr(graph_module, "call_sandbox", inspect)
    monkeypatch.setattr("app.domains.agents.tools.analysis.call_sandbox", execute)
    graph = graph_module.build_graph(MemorySaver(), agent_registry=registry, agent_settings={})
    seed_runtime(data_analysis_env, registry, graph)
    return SimpleNamespace(graph=graph, inspect=inspect, execute=execute, route=route)


@pytest.mark.parametrize("next_action", ["followup", "regenerate", "edit"])
async def test_chat_handoff_and_later_turns_pass_csvs_to_schema_inspection_and_execution(
    client, auth_headers, routed_analysis_env, session_factory, next_action,
):
    import uuid
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select
    from app.models import ChatAttachment, Conversation

    conversation = (await client.post("/api/conversations", headers=auth_headers)).json()
    cid = conversation["id"]
    names = ["customers.csv", "orders.csv", "products.csv"]
    ids = [uuid.uuid4() for _ in names]
    async with session_factory() as session:
        owner = await session.scalar(select(Conversation.user_id).where(Conversation.id == uuid.UUID(cid)))
        for index, (name, attachment_id) in enumerate(zip(names, ids, strict=True)):
            session.add(ChatAttachment(
                id=attachment_id, conversation_id=uuid.UUID(cid), user_id=owner,
                filename=name, mime_type="text/csv", extraction_status="ready",
                extracted_text="CSV preview only", s3_bucket="uploads", s3_key=f"tenant/{name}",
                created_at=datetime.now(UTC) + timedelta(seconds=index),
            ))
        await session.commit()

    first = await client.post(f"/api/chat/{cid}/stream", headers=auth_headers, json={
        "content": "Analyse these files in detail", "agent": "chat", "mode": "quick",
        "attachment_ids": [str(attachment_id) for attachment_id in ids],
    })
    assert "event: done" in first.text
    assert "event: error" not in first.text, first.text
    assert "event: chart" in first.text
    assert routed_analysis_env.execute.await_count == 1

    def assert_loaded_refs():
        for operation in [routed_analysis_env.inspect, routed_analysis_env.execute]:
            refs = operation.call_args.kwargs["dataframe_refs"]
            assert [ref["name"] for ref in refs] == ["df_1", "df_2", "df_3"]
            assert [ref["display_name"] for ref in refs] == names
            assert [ref["source_get_url"] for ref in refs] == [f"https://get/uploads/tenant/{name}" for name in names]

    assert_loaded_refs()
    detail = (await client.get(f"/api/conversations/{cid}", headers=auth_headers)).json()
    if next_action == "followup":
        response = await client.post(f"/api/chat/{cid}/stream", headers=auth_headers, json={
            "content": "Go deeper with more charts", "agent": "chat", "mode": "quick",
        })
    elif next_action == "regenerate":
        response = await client.post(f"/api/chat/{cid}/regenerate", headers=auth_headers, json={"mode": "quick"})
    else:
        response = await client.post(
            f"/api/chat/{cid}/messages/{detail['messages'][0]['id']}/edit", headers=auth_headers,
            json={"content": "Analyse these files with more charts", "mode": "quick"},
        )
    assert "event: done" in response.text
    assert "event: error" not in response.text, response.text
    assert "event: chart" in response.text
    assert routed_analysis_env.execute.await_count == 2
    assert_loaded_refs()
    values = (await routed_analysis_env.graph.aget_state({"configurable": {"thread_id": cid}})).values
    assert values["_execute_code_calls"] == 1
    detail = (await client.get(f"/api/conversations/{cid}", headers=auth_headers)).json()
    assert detail["messages"][-1]["chart_data"] == {"revenue": FAKE_CHART}


@pytest.mark.parametrize("checkpointed", [True, False])
async def test_routed_analyst_finishes_after_multiple_code_rounds_and_progress_update(
    client, auth_headers, routed_analysis_env, monkeypatch, checkpointed,
):
    registry, _ = await fastapi_app.state.runtime.for_tenant()
    report = "## Analysis\nVerified net sales: 1200.\n## Chart\n![Revenue](chart:revenue)"
    responses = []
    for index in range(3):
        responses.append(AIMessage(content="", tool_calls=[{
            "name": "execute_code", "id": f"analysis-{index}",
            "args": {"code": "print('verified metrics')", "task": "Calculate verified metrics"},
        }]))
    responses.extend([
        AIMessage(content="The audit found material data issues. I’m now charting the cleaned base."),
        AIMessage(content="", tool_calls=[{
            "name": "execute_code", "id": "make-chart",
            "args": {"code": "print('chart')", "task": "Create the revenue chart"},
        }]),
        AIMessage(content=report),
    ])
    monkeypatch.setattr(graph_module, "get_chat_model", lambda *args, **kwargs: ScriptedChatModel(responses=responses))
    graph = graph_module.build_graph(MemorySaver() if checkpointed else None, agent_registry=registry, agent_settings={})
    seed_runtime(fastapi_app.state.runtime, registry, graph)
    routed_analysis_env.execute.side_effect = [
        {"stdout": "Net sales: 1200", "error": None, "charts": {}} for _ in range(3)
    ] + [{"stdout": "chart made", "error": None, "charts": {"revenue": FAKE_CHART}}]
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    response = await client.post(f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={
        "agent": "chat", "content": "Analyse the data in detail with charts", "mode": "mid",
    })
    assert "event: error" not in response.text, response.text
    assert "Verified net sales: 1200" in response.text
    assert "event: chart" in response.text
    assert routed_analysis_env.execute.await_count == 4
    if checkpointed:
        values = (await graph.aget_state({"configurable": {"thread_id": convo["id"]}})).values
        assert len(values["orchestrator_history"]) == 1
        assert values["_analysis_completion_attempts"] == 1
        assert "now charting" not in values["orchestrator_history"][0]["output"]


async def test_progress_only_analyst_is_bounded_and_reports_incomplete_delivery(
    client, auth_headers, routed_analysis_env, monkeypatch,
):
    registry, _ = await fastapi_app.state.runtime.for_tenant()
    responses = [AIMessage(content="", tool_calls=[{
        "name": "execute_code", "id": "compute",
        "args": {"code": "print(1200)", "task": "Compute sales"},
    }])] + [AIMessage(content="I’m now charting the cleaned base.") for _ in range(6)]
    model = ScriptedChatModel(responses=responses)
    monkeypatch.setattr(graph_module, "get_chat_model", lambda *args, **kwargs: model)
    routed_analysis_env.execute.return_value = {"stdout": "Sales: 1200", "error": None, "charts": {}}
    graph = graph_module.build_graph(MemorySaver(), agent_registry=registry, agent_settings={})
    seed_runtime(fastapi_app.state.runtime, registry, graph)
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    response = await client.post(f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={
        "agent": "chat", "content": "Analyse the data with charts", "mode": "mid",
    })
    assert "event: error" not in response.text, response.text
    assert "The analysis did not finish" in response.text
    assert "event: chart" not in response.text
    assert model._call_count == 5


@pytest.mark.parametrize("checkpointed", [True, False])
async def test_long_routed_analysis_exceeds_default_graph_limit_and_finishes(
    client, auth_headers, routed_analysis_env, monkeypatch, checkpointed,
):
    registry, _ = await fastapi_app.state.runtime.for_tenant()
    responses = [AIMessage(content="", tool_calls=[{
        "name": "execute_code", "id": f"round-{index}",
        "args": {"code": "print('verified results')", "task": "Compute analysis results"},
    }]) for index in range(18)] + [AIMessage(content="Verified full analysis: sales 1200. ![Revenue](chart:revenue)")]
    def model(*args, **kwargs):
        if kwargs.get("temperature") == 0.1:
            return ScriptedChatModel(responses=[AIMessage(content="SATISFACTORY")])
        return ScriptedChatModel(responses=responses)
    monkeypatch.setattr(graph_module, "get_chat_model", model)
    graph = graph_module.build_graph(MemorySaver() if checkpointed else None, agent_registry=registry, agent_settings={})
    seed_runtime(fastapi_app.state.runtime, registry, graph)
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    response = await client.post(f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={
        "agent": "chat", "content": "Full analysis with charts", "mode": "deep",
    })
    assert "event: error" not in response.text, response.text
    assert "event: done" in response.text
    assert "Verified full analysis: sales 1200" in response.text
    assert "event: chart" in response.text
    assert routed_analysis_env.execute.await_count == 18


@pytest.mark.parametrize("checkpointed", [True, False])
async def test_graph_failure_at_synthesis_preserves_completed_analysis_and_charts(
    client, auth_headers, routed_analysis_env, monkeypatch, checkpointed,
):
    from langgraph.errors import GraphRecursionError

    registry, _ = await fastapi_app.state.runtime.for_tenant()
    graph = graph_module.build_graph(MemorySaver() if checkpointed else None, agent_registry=registry, agent_settings={})
    original_events = graph.astream_events

    async def fail_at_synthesis(*args, **kwargs):
        async for event in original_events(*args, **kwargs):
            if event.get("event") == "on_chain_start" and event.get("name") == "chat":
                raise GraphRecursionError("private implementation details")
            yield event

    monkeypatch.setattr(graph, "astream_events", fail_at_synthesis)
    seed_runtime(fastapi_app.state.runtime, registry, graph)
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()
    response = await client.post(f"/api/chat/{convo['id']}/stream", headers=auth_headers, json={
        "agent": "chat", "content": "Analyse and chart the data", "mode": "quick",
    })
    assert "event: error" in response.text
    assert '"code": "run_limit_reached"' in response.text
    assert "private implementation details" not in response.text
    assert "Partial results" in response.text
    assert "Here you go" in response.text
    assert "event: chart" in response.text
    assert "event: done" in response.text
    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    saved = detail["messages"][-1]
    assert saved["status"] == "error"
    assert saved["error_category"] == "run_limit_reached"
    assert "Partial results" in saved["content"]
    assert saved["chart_data"] == {"revenue": FAKE_CHART}
    assert saved["tool_calls_log"]
