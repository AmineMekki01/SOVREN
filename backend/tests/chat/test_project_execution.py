"""Project data survives the server-to-graph-to-sandbox boundary."""

import uuid
from unittest.mock import AsyncMock, patch
import pytest
from sqlalchemy import select
from app.models import ChatAttachment, Conversation
from app.domains.chat.routers import chat as chat_module
from tests.chat.test_data_analysis_flow import data_analysis_env  # noqa: F401

pytestmark = pytest.mark.asyncio


@pytest.mark.usefixtures("data_analysis_env")
async def test_project_spreadsheet_available_without_chat_attachment(
    client, auth_headers, session_factory, monkeypatch
):
    p = (
        await client.post(
            "/api/projects",
            headers=auth_headers,
            json={"name": "Launch", "instructions": "Report in euros"},
        )
    ).json()
    c = (
        await client.post("/api/conversations", headers=auth_headers, json={"project_id": p["id"]})
    ).json()
    async with session_factory() as db:
        owner = await db.scalar(
            select(Conversation.user_id).where(Conversation.id == uuid.UUID(c["id"]))
        )
        attachment = ChatAttachment(
            project_id=uuid.UUID(p["id"]),
            user_id=owner,
            filename="orders.csv",
            mime_type="text/csv",
            file_size=20,
            s3_bucket="uploads",
            s3_key="projects/orders.csv",
            extracted_text="sales\n42",
            extraction_status="ready",
        )
        db.add(attachment)
        await db.commit()
    captured = {}
    real = chat_module._make_stream_response

    def spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(chat_module, "_make_stream_response", spy)
    fake_execute = AsyncMock(
        return_value=("sales total 42", {"revenue": {"data": [], "layout": {"title": "Sales"}}})
    )
    with (
        patch("app.domains.agents.graph.builder.run_execute_code", fake_execute),
        patch(
            "app.domains.agents.graph.builder.resolve_s3_upload_client",
            AsyncMock(return_value=object()),
        ),
        patch(
            "app.domains.agents.graph.builder.presigned_get_url",
            lambda *a: "https://example.test/get",
        ),
        patch(
            "app.domains.agents.graph.builder.presigned_put_url",
            lambda *a: "https://example.test/put",
        ),
    ):
        response = await client.post(
            f"/api/chat/{c['id']}/stream",
            headers=auth_headers,
            json={"content": "chart sales", "agent": "data-analyst-test"},
        )
    assert response.status_code == 200 and "event: chart" in response.text
    assert "Report in euros" in captured["project_turn"].context
    refs = fake_execute.call_args.args[1]
    assert refs[0]["display_name"] == "orders.csv" and refs[0]["name"] == "df_1"
    assert f"/api/projects/{p['id']}/files/" in response.text
    # Explicit project deletion rebuilds the next turn without stale project context.
    await client.delete(f"/api/projects/{p['id']}", headers=auth_headers)
    with patch(
        "app.domains.agents.tools.analysis.call_sandbox",
        AsyncMock(return_value={"stdout": "ok", "error": None, "charts": {}}),
    ):
        await client.post(
            f"/api/chat/{c['id']}/stream",
            headers=auth_headers,
            json={"content": "summarise", "agent": "data-analyst-test"},
        )
    assert captured["project_turn"].context == "" and captured["project_turn"].attachments == []


async def test_workflow_agent_step_receives_project_context(client, auth_headers, session_factory):
    from unittest.mock import AsyncMock
    from app.core.execution_context import (
        ExecutionContext,
        set_execution_context,
        reset_execution_context,
    )
    from app.domains.agents.workflows.engine import _execute_agent_step

    p = (
        await client.post(
            "/api/projects",
            headers=auth_headers,
            json={"name": "Launch", "context": "Launch in Paris"},
        )
    ).json()
    c = (
        await client.post("/api/conversations", headers=auth_headers, json={"project_id": p["id"]})
    ).json()
    async with session_factory() as db:
        conv = await db.get(Conversation, uuid.UUID(c["id"]))
        ctx = ExecutionContext(
            user_id=str(conv.user_id), conversation_id=c["id"], tenant_id=str(conv.tenant_id)
        )
    graph = AsyncMock()
    graph.ainvoke.return_value = {"response_text": "Ready"}
    token = set_execution_context(ctx)
    try:
        await _execute_agent_step({"agent_slug": "chat"}, {"input": "Plan launch"}, "step1", graph)
    finally:
        reset_execution_context(token)
    state = graph.ainvoke.call_args.args[0]
    assert "Launch in Paris" in state["project_context"] and state["memory_disabled"] is True
