"""Chat SSE adapter for the standalone coding runtime, without provider calls."""
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.domains.chat.routers import chat
from app.domains.coding.runtime.types import RuntimeEvent, TurnResult
from app.models import Conversation, Message

pytestmark = pytest.mark.asyncio


async def test_coding_runtime_stream_emits_existing_sse_and_persists_message(
    session_factory, create_test_user, monkeypatch,
):
    user = await create_test_user("runtime-chat@example.test", "fixture-password")
    async with session_factory() as db:
        conversation = Conversation(user_id=user.id, entry_agent="coding_agent-1", title="Runtime chat")
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

    async def fake_resolve(_model):
        return "fixture-model"

    async def fake_credit(*_args, **_kwargs):
        return SimpleNamespace(hard_blocked=False, reserved_eur=None)

    async def fake_runtime(**_kwargs):
        await _kwargs["emit"](RuntimeEvent("message.delta", {"text": "done"}))
        await _kwargs["emit"](RuntimeEvent("tool.started", {
            "tool": "read_file", "call_id": "read-1", "arguments": {"path": "App.js"},
        }))
        return TurnResult("completed", text="done")

    monkeypatch.setattr(chat, "resolve_agent_model", fake_resolve)
    monkeypatch.setattr(chat, "estimate_reservation_eur", lambda *_a, **_k: 0.0)
    monkeypatch.setattr(chat, "check_and_reserve_credit", fake_credit)
    monkeypatch.setattr(chat, "run_coding_turn", fake_runtime)

    response = chat._coding_runtime_response(
        conversation_id=conversation.id, agent="coding_agent-1",
        llm_content="fix it", mode="auto", user=user,
        agent_row=SimpleNamespace(llm_model="fixture-model", agent_type="coding"),
        workspace=SimpleNamespace(id=uuid.uuid4(), repository="fixture-repo"),
        needs_title=False, title_content="", user_message_id=None,
    )
    events = [event async for event in response.body_iterator]
    assert any(event.get("event") == "agent" for event in events)
    assert any(event.get("event") == "token" for event in events)
    assert any(event.get("event") == "done" for event in events)

    async with session_factory() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == conversation.id))
        assert message is not None and message.content == "done"
        assert message.agent_type == "coding"
        assert message.tool_calls_log[0]["activity"]["step"] == "coding_activity"
