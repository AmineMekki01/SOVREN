"""File evidence stays bounded, readable and private across conversation paths."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select, update

from tests.chat.test_data_analysis_flow import data_analysis_env  # noqa: F401

from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.domains.agents.graph.builder import make_tools_node
from app.domains.chat.services import file_context
from app.models import ChatAttachment, Conversation, ConversationFolder

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def scope(session_factory, create_test_user):
    user = await create_test_user("file-reader@example.com", "pass123")
    async with session_factory() as db:
        project = ConversationFolder(
            user_id=user.id, tenant_id=user.tenant_id, name="Files", is_project=True
        )
        db.add(project)
        await db.flush()
        conv = Conversation(user_id=user.id, tenant_id=user.tenant_id, project_id=project.id)
        other = Conversation(user_id=user.id, tenant_id=user.tenant_id)
        db.add_all([conv, other])
        await db.flush()
        text = "preface\n" + "x" * 30000 + "\ntravel hotel allowance: 1100 MAD\n" + "y" * 20000
        files = [
            ChatAttachment(
                user_id=user.id,
                tenant_id=user.tenant_id,
                filename=f"file-{i}.pdf",
                mime_type="application/pdf",
                conversation_id=conv.id if i == 0 else other.id if i == 2 else None,
                project_id=project.id if i == 1 else None,
                s3_bucket="uploads",
                s3_key=f"uploads/{uuid.uuid4()}",
                extracted_text=text,
                extraction_status="ready",
            )
            for i in range(3)
        ]
        db.add_all(files)
        await db.commit()
    token = set_current_tenant(user.tenant_id)
    try:
        yield (
            {
                "user_id": str(user.id),
                "conversation_id": str(conv.id),
                "file_manifest": file_context.file_manifest(files),
            },
            files,
            conv,
            project,
        )
    finally:
        reset_current_tenant(token)


async def test_file_search_finds_late_passages_and_reads_bounded_sections(scope):
    state, files, _, _ = scope
    result = await file_context.search_files(state, "hotel allowance")
    assert {match["file_id"] for match in result["matches"]} == {str(files[0].id), str(files[1].id)}
    assert all(match["start_char"] > 20000 for match in result["matches"])
    assert all(len(match["text"]) <= 1800 for match in result["matches"])
    section = await file_context.read_file(state, str(files[0].id), 30000, 1000000)
    assert len(section["text"]) == 12000 and section["has_more"]
    assert "hotel allowance" in section["text"]
    assert "s3_key" not in section


async def test_manifest_does_not_grant_other_conversation_or_tenant_access(scope):
    state, files, _, _ = scope
    assert "error" in await file_context.read_file(state, str(files[2].id))
    assert "error" in await file_context.read_file(
        {**state, "user_id": str(uuid.uuid4())}, str(files[0].id)
    )
    token = set_current_tenant(uuid.uuid4())
    try:
        assert "error" in await file_context.read_file(state, str(files[0].id))
    finally:
        reset_current_tenant(token)
    assert "error" in await file_context.read_file({**state, "file_manifest": []}, str(files[0].id))


async def test_expiry_and_moved_project_revoke_checkpointed_files(scope, session_factory):
    state, files, conv, _ = scope
    async with session_factory() as db:
        await db.execute(
            update(ChatAttachment)
            .where(ChatAttachment.id == files[0].id)
            .values(retention_until=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.execute(
            update(Conversation).where(Conversation.id == conv.id).values(project_id=None)
        )
        await db.commit()
    assert "error" in await file_context.read_file(state, str(files[0].id))
    assert "error" in await file_context.read_file(state, str(files[1].id))
    assert await file_context.authorized_spreadsheets(state, [{"id": str(files[0].id)}]) == []


async def test_executor_reuses_file_citation_rank_and_denies_disabled_uploads(scope):
    state, files, _, _ = scope
    node = make_tools_node({"a": {"allow_uploads": True}})
    state = {
        **state,
        "current_agent": "a",
        "_file_tools_enabled": True,
        "_citation_registry": {str(files[0].id): 4},
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_file_section",
                        "id": "c1",
                        "args": {"file_id": str(files[0].id), "start_char": 30000},
                    }
                ],
            )
        ],
    }
    result = await node(state)
    payload = json.loads(result["messages"][0].content.split("\n", 1)[1])
    assert payload["citation_rank"] == 4 and "hotel allowance" in payload["text"]
    disabled = make_tools_node(
        {"a": {"allow_uploads": False, "selected_tools": ["read_file_section"]}}
    )
    result = await disabled(state)
    assert "not available" in result["messages"][0].content


async def test_deep_research_uses_the_same_scoped_readers_and_citations(scope):
    from app.domains.agents.specialties.deep_research import (
        DeepResearchConfig,
        _get_research_tools,
        researcher_tools,
    )

    state, files, _, _ = scope
    config = DeepResearchConfig(
        search_tools=[], file_scope=state, citation_registry={str(files[0].id): 7}
    )
    assert {"search_files", "read_file_section"}.issubset(
        {tool.name for tool in _get_research_tools(config)}
    )
    result = await researcher_tools(
        {
            "researcher_messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "read_file_section",
                            "id": "read",
                            "args": {"file_id": str(files[0].id), "start_char": 30000},
                        }
                    ],
                )
            ]
        },
        config,
    )
    assert result.update["sources"][0]["rank"] == 7
    assert "hotel allowance" in result.update["researcher_messages"][0].content
    # Saved/draft JSON can never manufacture runtime file grants.
    assert DeepResearchConfig.from_dict({"file_scope": state}).file_scope == {}


@pytest.mark.usefixtures("data_analysis_env")
async def test_chat_edit_and_regeneration_keep_clean_request_and_same_file_evidence(
    client,
    auth_headers,
    session_factory,
    monkeypatch,
):
    from fastapi import Response
    from app.domains.chat.routers import chat
    from app.models import Message

    conv = (await client.post("/api/conversations", headers=auth_headers)).json()
    conv_id = uuid.UUID(conv["id"])
    async with session_factory() as db:
        owner = await db.scalar(select(Conversation.user_id).where(Conversation.id == conv_id))
        attachment = ChatAttachment(
            conversation_id=conv_id,
            user_id=owner,
            filename="policy.pdf",
            mime_type="application/pdf",
            s3_bucket="uploads",
            s3_key="uploads/policy",
            extracted_text="DEEP INSTRUCTIONS " * 10000,
            extraction_status="ready",
        )
        db.add(attachment)
        await db.commit()
    calls = []

    def capture(**kwargs):
        calls.append(kwargs)
        return Response(content="ok")

    monkeypatch.setattr(chat, "_make_stream_response", capture)
    result = await client.post(
        f"/api/chat/{conv_id}/stream",
        headers=auth_headers,
        json={
            "agent": "data-analyst-test",
            "content": "summarize it",
            "attachment_ids": [str(attachment.id)],
        },
    )
    assert result.status_code == 200
    async with session_factory() as db:
        message_id = await db.scalar(select(Message.id).where(Message.conversation_id == conv_id))
    async with session_factory() as db:
        cached = await db.get(Conversation, conv_id)
        cached.history_summary = "obsolete context"
        cached.history_summary_message_count = 10
        cached.history_summary_source_hash = "a" * 64
        await db.commit()
    result = await client.post(
        f"/api/chat/{conv_id}/regenerate", headers=auth_headers, json={"mode": "quick"}
    )
    assert result.status_code == 200
    result = await client.post(
        f"/api/chat/{conv_id}/messages/{message_id}/edit",
        headers=auth_headers,
        json={"content": "only hotel limits", "mode": "quick"},
    )
    assert result.status_code == 200
    async with session_factory() as db:
        cached = await db.get(Conversation, conv_id)
        assert cached.history_summary is None
        assert cached.history_summary_source_hash is None
        assert cached.history_summary_message_count == 0
        assert cached.history_summary_revision == 2
    assert [call["llm_content"] for call in calls] == [
        "summarize it",
        "summarize it",
        "only hotel limits",
    ]
    assert all(
        [str(file.id) for file in call["file_attachments"]] == [str(attachment.id)]
        for call in calls
    )
    assert all(not hasattr(call["file_attachments"][0], "extracted_text") for call in calls)
