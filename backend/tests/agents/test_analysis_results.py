import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import delete, select, update

from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.domains.agents.graph import builder
from app.domains.agents.services import analysis_results as results
from app.domains.agents.tools.analysis import AnalysisOutput
from app.domains.chat.services.file_context import authorized_spreadsheets
from app.models import ChatAttachment, Message
from tests.chat.test_file_context import scope as scope
from tests.chat.test_data_analysis_flow import data_analysis_env  # noqa: F401

pytestmark = pytest.mark.asyncio


async def saved(state):
    state.setdefault("agent_message_id", str(uuid.uuid4()))
    files = await authorized_spreadsheets(state, [{"id": state["file_manifest"][0]["id"]}])
    values, notes = results.package_results(
        {
            "sales": {
                "kind": "json",
                "description": "Reported prices, including unusual prices",
                "data": {"sales": 120, "cost": 80},
            }
        },
        state,
        "save_result(...)",
        files,
    )
    assert not notes
    return values


async def test_saved_results_restore_with_provenance_and_disappear_after_source_answer_deletion(
    scope, session_factory
):
    state, _, conv, _ = scope
    values = await saved(state)
    id = next(iter(values))
    async with session_factory() as db:
        message = Message(
            id=uuid.UUID(state["agent_message_id"]),
            conversation_id=conv.id,
            content="report",
            role="assistant",
            analysis_results=values,
        )
        db.add(message)
        await db.commit()
        db.add_all([
            Message(conversation_id=conv.id, content="ordinary answer", role="assistant", analysis_results=None)
            for _ in range(60)
        ])
        await db.commit()
    restored = await results.restore_results(state)
    assert restored[id]["data"] == {"sales": 120, "cost": 80}
    read = await results.read_result({**state, "analysis_results": restored}, id)
    assert json.loads(read["text"])["sales"] == 120 and read["code_sha256"]
    assert "code" not in results.result_manifest(restored)[0]
    next_turn = {**state, "agent_message_id": str(uuid.uuid4())}
    assert await results.allowed_results(next_turn, restored)
    async with session_factory() as db:
        await db.execute(delete(Message).where(Message.id == message.id))
        await db.commit()
    assert await results.restore_results(state) == {}
    assert await results.allowed_results(next_turn, restored) == {}


@pytest.mark.parametrize("change", ["version", "expiry", "owner", "tenant", "manifest"])
async def test_stale_or_inaccessible_result_inputs_are_rejected(scope, session_factory, change):
    state, files, _, _ = scope
    values = await saved(state)
    token = None
    if change == "version":
        async with session_factory() as db:
            await db.execute(
                update(ChatAttachment)
                .where(ChatAttachment.id == files[0].id)
                .values(s3_key="different-version")
            )
            await db.commit()
    elif change == "expiry":
        next(iter(values.values()))["expires_at"] = (
            datetime.now(UTC) - timedelta(seconds=1)
        ).isoformat()
    elif change == "owner":
        state = {**state, "user_id": str(uuid.uuid4())}
    elif change == "tenant":
        token = set_current_tenant(uuid.uuid4())
    else:
        state = {**state, "file_manifest": []}
    try:
        assert await results.allowed_results(state, values) == {}
    finally:
        if token:
            reset_current_tenant(token)


async def test_next_code_call_loads_only_selected_authorized_saved_values(scope, monkeypatch):
    state, _, _, _ = scope
    values = await saved(state)
    id = next(iter(values))
    execute = AsyncMock(
        return_value=AnalysisOutput("profit 40", {}, {"profit": {"kind": "json", "data": 40}})
    )
    monkeypatch.setattr(builder, "run_execute_code", execute)
    node = builder.make_tools_node(
        {"a": {"allow_uploads": True, "selected_tools": ["execute_code"]}}
    )
    state = {
        **state,
        "current_agent": "a",
        "analysis_results": values,
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "execute_code",
                        "id": "code",
                        "args": {"code": "print(results)", "result_ids": [id]},
                    }
                ],
            )
        ],
    }
    result = await node(state)
    assert execute.call_args.kwargs["saved_results"] == {id: {"sales": 120, "cost": 80}}
    item = next(iter(result["new_analysis_results"].values()))
    assert item["parents"] == [id] and item["files"] == values[id]["files"]
    assert "result_" in result["messages"][0].content
    execute.reset_mock()
    state["messages"][0].tool_calls[0]["args"]["result_ids"] = ["not-accessible"]
    rejected = await node(state)
    execute.assert_not_awaited()
    assert "unavailable" in rejected["messages"][0].content


async def test_artifact_size_and_nonfinite_values_are_rejected(scope):
    state, _, _, _ = scope
    outputs = {
        "large": {"kind": "json", "data": "x" * 200000},
        "nan": {"kind": "json", "data": float("nan")},
    }
    values, notes = results.package_results(outputs, state, "code", [])
    assert not values and len(notes) == 2


async def test_result_storage_quota_is_shared_between_code_outputs(scope):
    state, _, _, _ = scope
    await saved(state)
    output = {str(i): {"kind": "json", "data": "x" * 120000} for i in range(3)}
    first, notes = results.package_results(output, state, "code", [])
    assert len(first) == 3 and not notes
    second, notes = results.package_results(output, {**state, "new_analysis_results": first}, "code", [])
    assert len(second) == 1 and len(notes) == 2
    assert len(json.dumps({**first, **second}).encode()) <= results.MAX_TOTAL_BYTES


@pytest.mark.usefixtures("data_analysis_env")
async def test_stream_persists_results_and_editing_the_origin_removes_them(
    client, auth_headers, session_factory, monkeypatch
):
    from tests.chat.test_data_analysis_flow import ScriptedChatModel, FAKE_CHART

    conv = (await client.post("/api/conversations", headers=auth_headers)).json()
    conv_id = uuid.UUID(conv["id"])
    execute = AsyncMock(
        return_value=AnalysisOutput(
            "sales 120",
            {"revenue": FAKE_CHART},
            {
                "sales": {"kind": "json", "data": {"sales": 120}},
            },
        )
    )
    monkeypatch.setattr(builder, "run_execute_code", execute)
    prompts = []
    original = ScriptedChatModel._agenerate

    async def capture(self, messages, *args, **kwargs):
        prompts.append(messages[0].content)
        return await original(self, messages, *args, **kwargs)

    monkeypatch.setattr(ScriptedChatModel, "_agenerate", capture)
    response = await client.post(
        f"/api/chat/{conv_id}/stream",
        headers=auth_headers,
        json={"content": "compute sales", "agent": "data-analyst-test"},
    )
    assert response.status_code == 200 and "event: done" in response.text
    async with session_factory() as db:
        stored = await db.scalar(
            select(Message.analysis_results).where(
                Message.conversation_id == conv_id, Message.role == "assistant"
            )
        )
        origin_user_id = await db.scalar(
            select(Message.id).where(Message.conversation_id == conv_id, Message.role == "user")
        )
    id = next(iter(stored))
    assert stored[id]["data"] == {"sales": 120}
    prompts.clear()
    await client.post(
        f"/api/chat/{conv_id}/stream",
        headers=auth_headers,
        json={"content": "explain the previous calculation", "agent": "data-analyst-test"},
    )
    assert any(id in prompt for prompt in prompts)
    prompts.clear()
    response = await client.post(
        f"/api/chat/{conv_id}/messages/{origin_user_id}/edit",
        headers=auth_headers,
        json={"content": "replace the original task", "mode": "quick"},
    )
    assert response.status_code == 200
    assert all(id not in prompt for prompt in prompts)


async def test_saved_result_reader_cannot_bypass_disabled_upload_policy(scope):
    state, _, _, _ = scope
    values = await saved(state)
    node = builder.make_tools_node(
        {"a": {"allow_uploads": False, "selected_tools": ["read_analysis_result"]}}
    )
    result = await node(
        {
            **state,
            "current_agent": "a",
            "analysis_results": values,
            "_analysis_results_enabled": True,
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "read_analysis_result",
                            "id": "read",
                            "args": {"result_id": next(iter(values))},
                        }
                    ],
                )
            ],
        }
    )
    assert "not available" in result["messages"][0].content
