"""Project lifecycle, privacy, provenance, file scopes and bounded turn context."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from app.models import ChatAttachment, Conversation, Message, User
from app.domains.chat.services.projects import build_project_context

pytestmark = pytest.mark.asyncio


async def project(client, headers, **kwargs):
    response = await client.post(
        "/api/projects", headers=headers, json={"name": "Launch", **kwargs}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def chat(client, headers, project_id=None):
    response = await client.post(
        "/api/conversations", headers=headers, json={"project_id": project_id}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_projects_crud_convert_and_keep_chats(client, auth_headers):
    folder = (
        await client.post(
            "/api/conversation-folders", headers=auth_headers, json={"name": "Existing"}
        )
    ).json()
    c = await chat(client, auth_headers)
    await client.patch(
        f"/api/conversations/{c['id']}/folder",
        headers=auth_headers,
        json={"folder_id": folder["id"]},
    )
    p = (
        await client.post(
            f"/api/projects/from-folder/{folder['id']}",
            headers=auth_headers,
            json={"name": "Project", "instructions": "Use euros"},
        )
    ).json()
    assert p["id"] == folder["id"]
    assert (await client.get("/api/conversation-folders", headers=auth_headers)).json() == []
    assert (await client.get(f"/api/conversations/{c['id']}", headers=auth_headers)).json()[
        "project_id"
    ] == p["id"]
    assert (
        await client.delete(f"/api/conversation-folders/{p['id']}", headers=auth_headers)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/projects/{p['id']}", headers=auth_headers, json={"context": "Launch in Paris"}
        )
    ).json()["context"] == "Launch in Paris"
    assert (
        await client.delete(f"/api/projects/{p['id']}", headers=auth_headers)
    ).status_code == 204
    assert (await client.get(f"/api/conversations/{c['id']}", headers=auth_headers)).json()[
        "folder_id"
    ] is None


async def test_private_project_endpoints(client, auth_headers, other_headers):
    p = await project(client, auth_headers)
    assert (await client.get("/api/projects")).status_code == 401
    assert (await client.get("/api/projects", headers=other_headers)).json() == []
    for suffix in ["", "/files", "/memory"]:
        assert (
            await client.get(f"/api/projects/{p['id']}{suffix}", headers=other_headers)
        ).status_code == 404
    assert (
        await client.patch(
            f"/api/projects/{p['id']}", headers=other_headers, json={"name": "Other"}
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/projects/{p['id']}", headers=other_headers)
    ).status_code == 404
    assert (
        await client.post("/api/conversations", headers=other_headers, json={"project_id": p["id"]})
    ).status_code == 404
    assert (
        await client.post("/api/projects", headers=auth_headers, json={"name": "  "})
    ).status_code == 422


async def test_memory_provenance_edit_exclusion_and_membership(
    client, auth_headers, session_factory
):
    p = await project(client, auth_headers, instructions="Use euros", context="Paris launch")
    c1 = await chat(client, auth_headers, p["id"])
    c2 = await chat(client, auth_headers, p["id"])
    outside = await chat(client, auth_headers)
    async with session_factory() as db:
        source = Message(
            conversation_id=uuid.UUID(c1["id"]),
            role="assistant",
            content="Budget agreed: 42000 euros",
            status="success",
        )
        db.add_all(
            [
                source,
                Message(
                    conversation_id=uuid.UUID(c1["id"]),
                    role="assistant",
                    content="Error secret",
                    status="error",
                ),
                Message(
                    conversation_id=uuid.UUID(outside["id"]),
                    role="assistant",
                    content="Other project secret",
                    status="success",
                ),
            ]
        )
        await db.commit()
        source_id = str(source.id)
    endpoint = f"/api/projects/{p['id']}/memory"
    rows = (await client.get(endpoint, headers=auth_headers)).json()
    assert len(rows) == 1 and rows[0]["source_conversation_id"] == c1["id"]
    assert (
        await client.put(
            f"{endpoint}/{source_id}",
            headers=auth_headers,
            json={"content": "Budget corrected: 43000 euros"},
        )
    ).status_code == 204
    async with session_factory() as db:
        context = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(c2["id"])), "budget"
        )
        assert "43000 euros" in context.context and c1["id"] in context.context
        assert (
            "Error secret" not in context.context and "Other project secret" not in context.context
        )
        own = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(c1["id"])), "budget"
        )
        assert "43000 euros" not in own.context
    assert (
        await client.patch(
            f"/api/conversations/{c1['id']}/project-memory",
            headers=auth_headers,
            json={"enabled": False},
        )
    ).status_code == 200
    assert (await client.get(endpoint, headers=auth_headers)).json() == []
    await client.patch(
        f"/api/conversations/{c1['id']}/project-memory",
        headers=auth_headers,
        json={"enabled": True},
    )
    assert len((await client.get(endpoint, headers=auth_headers)).json()) == 1
    assert (await client.delete(f"{endpoint}/{source_id}", headers=auth_headers)).status_code == 204
    assert (await client.get(endpoint, headers=auth_headers)).json() == []
    fact = (
        await client.post(endpoint, headers=auth_headers, json={"content": "Launch: June"})
    ).json()
    assert fact["source_conversation_id"] is None
    await client.patch(
        f"/api/projects/{p['id']}", headers=auth_headers, json={"memory_enabled": False}
    )
    async with session_factory() as db:
        context = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(c2["id"])), "launch"
        )
        assert "Use euros" in context.context and "Launch: June" not in context.context
    await client.delete(f"{endpoint}/{fact['id']}", headers=auth_headers)
    destination = await project(client, auth_headers, name="Other project")
    await client.patch(
        f"/api/conversations/{c1['id']}/project",
        headers=auth_headers,
        json={"project_id": destination["id"], "confirm_context_change": True},
    )
    assert (
        await client.put(
            f"{endpoint}/{source_id}",
            headers=auth_headers,
            json={"content": "No longer accessible"},
        )
    ).status_code == 404


async def test_context_files_expiry_budgets_and_clearing(
    client, auth_headers, other_headers, session_factory
):
    p = await project(client, auth_headers, instructions="x" * 6000, context="y" * 12000)
    c = await chat(client, auth_headers, p["id"])
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "tester@example.com"))
        f = ChatAttachment(
            project_id=uuid.UUID(p["id"]),
            user_id=user.id,
            filename="orders.csv",
            mime_type="text/csv",
            file_size=100,
            s3_bucket="private",
            s3_key="orders",
            extracted_text="sales,profit\n100,40",
            extraction_status="ready",
        )
        expired = ChatAttachment(
            project_id=uuid.UUID(p["id"]),
            user_id=user.id,
            filename="expired.csv",
            file_size=5,
            s3_bucket="private",
            s3_key="expired",
            extracted_text="Expired secret",
            extraction_status="ready",
            retention_until=datetime.now(timezone.utc) - timedelta(days=1),
        )
        db.add_all([f, expired])
        await db.commit()
        file_id = str(f.id)
        conv = await db.get(Conversation, uuid.UUID(c["id"]))
        context = await build_project_context(db, conv, "sales")
        assert len(context.context) <= 22000 and len(context.file_context) <= 10000
        assert (
            "sales,profit" in context.file_context and "Expired secret" not in context.file_context
        )
        assert [item.id for item in context.attachments] == [f.id]
    endpoint = f"/api/projects/{p['id']}/files"
    assert len((await client.get(endpoint, headers=auth_headers)).json()) == 1
    for suffix in ["", "/download"]:
        assert (
            await client.get(f"{endpoint}/{file_id}{suffix}", headers=other_headers)
        ).status_code == 404
    assert (await client.delete(f"{endpoint}/{file_id}", headers=other_headers)).status_code == 404
    destination = await project(client, auth_headers, name="Other project")
    await client.patch(
        f"/api/conversations/{c['id']}/project",
        headers=auth_headers,
        json={"project_id": destination["id"], "confirm_context_change": True},
    )
    async with session_factory() as db:
        context = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(c["id"])), "sales"
        )
        assert (
            "Other project" in context.context
            and not context.attachments
            and not context.file_context
        )
    assert (await client.delete(f"{endpoint}/{file_id}", headers=auth_headers)).status_code == 204


async def test_project_upload_uses_shared_storage_and_unique_keys(
    client, auth_headers, session_factory, monkeypatch
):
    from unittest.mock import Mock, AsyncMock
    from app.models import Connector, UploadSettings
    from app.domains.chat.routers import uploads

    p = await project(client, auth_headers)
    async with session_factory() as db:
        connector = Connector(name="Upload", slug="upload", connector_type="s3", config={})
        db.add(connector)
        await db.flush()
        db.add(UploadSettings(enabled=True, s3_bucket="private", s3_connector_id=connector.id))
        await db.commit()
    s3 = Mock()
    monkeypatch.setattr(uploads, "get_connector_credentials", lambda _: {})
    monkeypatch.setattr(uploads, "_get_s3_client", lambda _: s3)
    monkeypatch.setattr(uploads, "parse_upload", AsyncMock(return_value="sales\n42"))
    # Usage records are covered separately; don't initialize provider/runtime state here.
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", AsyncMock())
    endpoint = f"/api/projects/{p['id']}/files"
    results = []
    for _ in range(2):
        response = await client.post(
            endpoint, headers=auth_headers, files={"file": ("orders.csv", b"sales\n42", "text/csv")}
        )
        assert response.status_code == 201, response.text
        results.append(response.json())
    keys = [call.kwargs["Key"] for call in s3.put_object.call_args_list]
    assert len(set(keys)) == 2 and all(f"projects/{p['id']}" in key for key in keys)
    async with session_factory() as db:
        attachment = await db.get(ChatAttachment, uuid.UUID(results[0]["id"]))
        assert attachment.conversation_id is None and str(attachment.project_id) == p["id"]
    client_builder = AsyncMock(return_value=s3)
    monkeypatch.setattr("app.domains.connectors.services.s3_client.build_s3_client", client_builder)
    s3.generate_presigned_url.return_value = "https://storage.example.test/orders.csv?signed=yes"
    response = await client.get(f"{endpoint}/{results[0]['id']}/download", headers=auth_headers)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    s3.generate_presigned_url.return_value = "javascript:alert(1)"
    assert (
        await client.get(f"{endpoint}/{results[0]['id']}/download", headers=auth_headers)
    ).status_code == 503


async def test_project_guides_routing_without_granting_agent_access(monkeypatch):
    from unittest.mock import AsyncMock
    from langchain_core.messages import HumanMessage
    from app.domains.agents.graph import builder
    from app.domains.agents.runtime.registry import AgentSpec

    registry = {
        "chat": AgentSpec(slug="chat", name="Chat", description="General", is_router=True),
        "finance": AgentSpec(slug="finance", name="Finance", description="Budgets"),
        "hr": AgentSpec(slug="hr", name="HR", description="Policies"),
    }
    route = AsyncMock(return_value="finance")
    monkeypatch.setattr(builder, "_llm_route", route)
    result = await builder.make_router_node(registry, {}, {"chat"})(
        {
            "messages": [HumanMessage(content="What is our budget?")],
            "current_agent": "chat",
            "orchestrator_agent": "chat",
            "user_allowed_slugs": ["chat", "finance"],
            "project_context": "Project budget is in euros",
            "memory_disabled": True,
        }
    )
    assert result["current_agent"] == "finance"
    assert "euros" in route.call_args.kwargs["profile_context"]
    assert set(route.call_args.args[2]) == {"chat", "finance"}
