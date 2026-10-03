"""End-to-end: a data_analysis agent's execute_code call produces a chart,
which must show up as an SSE 'chart' event and on the persisted Message."""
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

    messages_res = await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)
    messages = messages_res.json()["messages"]
    assistant_messages = [m for m in messages if m["role"] == "assistant"]
    assert assistant_messages, "expected at least one assistant message"
    assert assistant_messages[-1]["chart_data"] == {"revenue": FAKE_CHART}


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

    from sqlalchemy import select as _select

    from app.models import ChatAttachment, Conversation

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    async with session_factory() as session:
        owner_id = (await session.scalars(
            _select(Conversation.user_id).where(Conversation.id == _uuid.UUID(convo["id"]))
        )).one()
        for fname in ("customers.csv", "orders.csv"):
            session.add(ChatAttachment(
                id=_uuid.uuid4(), conversation_id=_uuid.UUID(convo["id"]), user_id=owner_id,
                filename=fname, mime_type="text/csv",
                s3_bucket="uploads", s3_key=f"tenant/{fname}",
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
