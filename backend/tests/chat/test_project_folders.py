"""Folders organize chats; project membership alone controls shared context."""

import uuid
import pytest
from app.models import Conversation, Message
from app.domains.chat.services.projects import (
    build_project_context,
    list_project_memories,
    get_owned_project,
)

pytestmark = pytest.mark.asyncio


async def project(client, headers, name="Finance"):
    result = await client.post(
        "/api/projects",
        headers=headers,
        json={"name": name, "instructions": f"{name} instructions"},
    )
    assert result.status_code == 201, result.text
    return result.json()


async def folder(client, headers, project_id=None, name="Audit"):
    result = await client.post(
        "/api/conversation-folders", headers=headers, json={"name": name, "project_id": project_id}
    )
    assert result.status_code == 201, result.text
    return result.json()


async def chat(client, headers, project_id=None, folder_id=None):
    result = await client.post(
        "/api/conversations",
        headers=headers,
        json={"project_id": project_id, "folder_id": folder_id},
    )
    assert result.status_code == 201, result.text
    return result.json()


async def test_folder_moves_and_deletion_preserve_context_and_memory(
    client, auth_headers, session_factory
):
    p = await project(client, auth_headers)
    f = await folder(client, auth_headers, p["id"])
    other = await folder(client, auth_headers, p["id"], name="Reports")
    c = await chat(client, auth_headers, p["id"], f["id"])
    reader = await chat(client, auth_headers, p["id"])
    assert c["project_id"] == p["id"] and c["folder_id"] == f["id"]
    async with session_factory() as db:
        db.add(
            Message(
                conversation_id=uuid.UUID(c["id"]),
                role="assistant",
                content="The approved budget is 42000",
                status="success",
            )
        )
        await db.commit()
    moved = await client.patch(
        f"/api/conversations/{c['id']}/folder",
        headers=auth_headers,
        json={"folder_id": other["id"]},
    )
    assert moved.json()["project_id"] == p["id"] and moved.json()["folder_id"] == other["id"]
    renamed = await client.put(
        f"/api/conversation-folders/{other['id']}",
        headers=auth_headers,
        json={"name": "Final reports"},
    )
    assert renamed.json()["project_id"] == p["id"]
    async with session_factory() as db:
        context = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(reader["id"])), "budget"
        )
        assert "42000" in context.context and "Finance instructions" in context.context
    assert (
        await client.delete(f"/api/conversation-folders/{other['id']}", headers=auth_headers)
    ).status_code == 204
    detail = (await client.get(f"/api/conversations/{c['id']}", headers=auth_headers)).json()
    assert detail["project_id"] == p["id"] and detail["folder_id"] is None
    async with session_factory() as db:
        p_model = await get_owned_project(
            db, uuid.UUID(p["id"]), (await db.get(Conversation, uuid.UUID(c["id"]))).user_id
        )
        assert len(await list_project_memories(db, p_model)) == 1
    unfiled = (await client.get("/api/conversations?unfiled=true", headers=auth_headers)).json()
    assert not any(item["id"] == c["id"] for item in unfiled)
    all_project = (
        await client.get(f"/api/conversations?project_id={p['id']}", headers=auth_headers)
    ).json()
    assert {item["id"] for item in all_project} == {c["id"], reader["id"]}


async def test_folder_scope_cannot_change_project_membership(client, auth_headers):
    p, q = await project(client, auth_headers), await project(client, auth_headers, "HR")
    global_folder = await folder(client, auth_headers)
    own_folder = await folder(client, auth_headers, p["id"])
    other_folder = await folder(client, auth_headers, q["id"])
    c = await chat(client, auth_headers, p["id"])
    standalone = await chat(client, auth_headers)
    for destination in [global_folder["id"], other_folder["id"]]:
        response = await client.patch(
            f"/api/conversations/{c['id']}/folder",
            headers=auth_headers,
            json={"folder_id": destination},
        )
        assert response.status_code == 409
    assert (
        await client.patch(
            f"/api/conversations/{standalone['id']}/folder",
            headers=auth_headers,
            json={"folder_id": own_folder["id"]},
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/api/conversations/{c['id']}/folder",
            headers=auth_headers,
            json={"folder_id": p["id"]},
        )
    ).status_code == 404
    no_folder = await client.patch(
        f"/api/conversations/{c['id']}/folder", headers=auth_headers, json={"folder_id": None}
    )
    assert no_folder.json()["project_id"] == p["id"]
    assert (
        await client.post(
            "/api/conversations",
            headers=auth_headers,
            json={"project_id": p["id"], "folder_id": global_folder["id"]},
        )
    ).status_code == 409
    assert (
        await client.post(
            "/api/conversation-folders",
            headers=auth_headers,
            json={"name": "Nested", "project_id": own_folder["id"]},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/projects/from-folder/{own_folder['id']}",
            headers=auth_headers,
            json={"name": "Nested project"},
        )
    ).status_code == 409


async def test_project_transfer_is_explicit_and_rescopes_memory(
    client, auth_headers, other_headers, session_factory
):
    p, q = await project(client, auth_headers), await project(client, auth_headers, "HR")
    f = await folder(client, auth_headers, p["id"])
    c = await chat(client, auth_headers, p["id"], f["id"])
    async with session_factory() as db:
        db.add(
            Message(
                conversation_id=uuid.UUID(c["id"]),
                role="assistant",
                content="A previous decision",
                status="success",
            )
        )
        await db.commit()
    endpoint = f"/api/conversations/{c['id']}/project"
    assert (
        await client.patch(endpoint, headers=auth_headers, json={"project_id": q["id"]})
    ).status_code == 409
    assert (
        await client.patch(
            endpoint,
            headers=other_headers,
            json={"project_id": q["id"], "confirm_context_change": True},
        )
    ).status_code == 404
    assert (
        await client.patch(
            endpoint,
            headers=auth_headers,
            json={"project_id": None, "confirm_context_change": True},
        )
    ).status_code == 422
    moved = await client.patch(
        endpoint, headers=auth_headers, json={"project_id": q["id"], "confirm_context_change": True}
    )
    assert moved.json()["project_id"] == q["id"] and moved.json()["folder_id"] is None
    assert (await client.get(f"/api/projects/{p['id']}/memory", headers=auth_headers)).json() == []
    assert (
        len((await client.get(f"/api/projects/{q['id']}/memory", headers=auth_headers)).json()) == 1
    )
    async with session_factory() as db:
        context = await build_project_context(
            db, await db.get(Conversation, uuid.UUID(c["id"])), "instructions"
        )
        assert (
            "HR instructions" in context.context and "Finance instructions" not in context.context
        )
    standalone = await chat(
        client, auth_headers, folder_id=(await folder(client, auth_headers))["id"]
    )
    joined = await client.patch(
        f"/api/conversations/{standalone['id']}/project",
        headers=auth_headers,
        json={"project_id": p["id"]},
    )
    assert joined.json()["project_id"] == p["id"] and joined.json()["folder_id"] is None


async def test_scoped_folder_ownership_and_project_delete(client, auth_headers, other_headers):
    p = await project(client, auth_headers)
    f = await folder(client, auth_headers, p["id"])
    c = await chat(client, auth_headers, p["id"], f["id"])
    assert (
        await client.post(
            "/api/conversation-folders",
            headers=other_headers,
            json={"name": "Intruder", "project_id": p["id"]},
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/conversation-folders/{f['id']}", headers=other_headers)
    ).status_code == 404
    assert (
        await client.delete(f"/api/projects/{p['id']}", headers=auth_headers)
    ).status_code == 204
    detail = (await client.get(f"/api/conversations/{c['id']}", headers=auth_headers)).json()
    assert detail["project_id"] is None and detail["folder_id"] is None
    assert (await client.get("/api/conversation-folders", headers=auth_headers)).json() == []


async def test_folder_transfer_rejects_a_foreign_destination(client, auth_headers, other_headers):
    own = await project(client, auth_headers)
    foreign = await project(client, other_headers)
    c = await chat(client, auth_headers, own["id"])
    response = await client.patch(
        f"/api/conversations/{c['id']}/project",
        headers=auth_headers,
        json={"project_id": foreign["id"], "confirm_context_change": True},
    )
    assert response.status_code == 404
    detail = (await client.get(f"/api/conversations/{c['id']}", headers=auth_headers)).json()
    assert detail["project_id"] == own["id"]
