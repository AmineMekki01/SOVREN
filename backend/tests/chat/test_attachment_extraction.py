"""Blocking work stays off the event loop; attachment extraction is durable.

Upload handlers may keep short request-coupled work in a thread, but a slow
S3 or parser call must never hold the event loop, and anything big is handed
to Celery with a durable status the client can poll.
"""
import asyncio
import io
import time
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import select

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat import tasks as tasks_module
from app.domains.chat.routers import uploads as uploads_module
from app.main import app as fastapi_app
from app.models import AgentSettings, ChatAttachment, Conversation, Message, User
from tests.conftest import DEFAULT_TEST_TENANT, seed_runtime

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def upload_env(session_factory, monkeypatch):
    """Uploads enabled, S3 connector + creds + boto client all faked."""
    from app.models import Connector, Secret, UploadSettings

    fake_s3 = MagicMock()
    async with session_factory() as session:
        secret = Secret(
            slug="s3-test", name="S3 test", secret_type="s3",
            credentials_encrypted="unused",
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="s3-uploads", name="S3 uploads", connector_type="s3",
            secret_id=secret.id,
        )
        session.add(connector)
        await session.flush()
        session.add(UploadSettings(
            enabled=True, s3_connector_id=connector.id, s3_bucket="test-bucket",
        ))
        await session.commit()

    monkeypatch.setattr(
        uploads_module, "get_connector_credentials",
        lambda c: {"access_key": "x", "secret_key": "y"},
    )
    monkeypatch.setattr(uploads_module, "_get_s3_client", lambda creds: fake_s3)
    monkeypatch.setattr(
        "app.domains.usage.services.token_tracker.record_usage", AsyncMock()
    )
    return fake_s3


async def _convo(client, auth_headers) -> dict:
    return (await client.post("/api/conversations", headers=auth_headers)).json()


async def _auth_user(session_factory) -> User:
    """The user auth_headers signs in as (created by that fixture)."""
    async with session_factory() as session:
        return (
            await session.execute(
                select(User).where(User.email == "tester@example.com")
            )
        ).scalar_one()


async def _attachment(session_factory, *, status, user, conversation_id, **kw):
    att = ChatAttachment(
        conversation_id=conversation_id,
        user_id=user.id,
        tenant_id=user.tenant_id or DEFAULT_TEST_TENANT,
        filename=kw.pop("filename", "doc.txt"),
        mime_type="text/plain",
        file_size=10,
        s3_bucket="b",
        s3_key="k",
        extraction_status=status,
        **kw,
    )
    async with session_factory() as session:
        session.add(att)
        await session.commit()
        return att.id


async def test_slow_s3_put_does_not_block_unrelated_request(
    client, auth_headers, upload_env
):
    """A put_object that takes half a second must not stall an unrelated
    request issued at the same time -- the handler hands it to a thread."""
    def _slow_put(**kwargs):
        time.sleep(0.5)

    upload_env.put_object.side_effect = _slow_put
    convo = await _convo(client, auth_headers)

    async def _probe():
        t0 = time.monotonic()
        res = await client.get("/api/conversations", headers=auth_headers)
        return res, time.monotonic() - t0

    (upload_res,), (probe_res, probe_elapsed) = await asyncio.gather(
        asyncio.gather(
            client.post(
                f"/api/chat/{convo['id']}/upload",
                headers=auth_headers,
                files={"file": ("note.txt", b"hello", "text/plain")},
            )
        ),
        _probe(),
    )
    assert upload_res.status_code == 200
    assert probe_res.status_code == 200
    assert probe_elapsed < 0.45


async def test_small_upload_parses_inline_and_reports_ready(
    client, auth_headers, upload_env
):
    convo = await _convo(client, auth_headers)
    res = await client.post(
        f"/api/chat/{convo['id']}/upload",
        headers=auth_headers,
        files={"file": ("note.txt", b"hello world", "text/plain")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["extraction_status"] == "ready"
    assert body["extracted_text"] == "hello world"


async def test_csv_parser_offload_keeps_the_loop_free(
    client, auth_headers, upload_env, monkeypatch
):
    def _slow_parse(content: bytes) -> str:
        time.sleep(0.5)
        return "parsed"

    monkeypatch.setattr(
        "app.domains.chat.services.parsers._parse_csv", _slow_parse
    )
    convo = await _convo(client, auth_headers)

    async def _probe():
        t0 = time.monotonic()
        res = await client.get("/api/conversations", headers=auth_headers)
        return res, time.monotonic() - t0

    (upload_res,), (probe_res, probe_elapsed) = await asyncio.gather(
        asyncio.gather(
            client.post(
                f"/api/chat/{convo['id']}/upload",
                headers=auth_headers,
                files={"file": ("t.csv", b"a,b\n1,2", "text/csv")},
            )
        ),
        _probe(),
    )
    assert upload_res.status_code == 200
    assert probe_res.status_code == 200
    assert probe_elapsed < 0.45


async def test_large_upload_hands_extraction_to_celery(
    client, auth_headers, upload_env, monkeypatch
):
    monkeypatch.setattr(uploads_module, "_ASYNC_EXTRACTION_MIN_BYTES", 1)
    dispatched = MagicMock()
    monkeypatch.setattr(
        tasks_module.extract_attachment_text, "apply_async", dispatched
    )

    convo = await _convo(client, auth_headers)
    res = await client.post(
        f"/api/chat/{convo['id']}/upload",
        headers=auth_headers,
        files={"file": ("big.txt", b"way over one byte", "text/plain")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["extraction_status"] == "extracting"
    assert body["extracted_text"] is None

    dispatched.assert_called_once()
    kwargs = dispatched.call_args.kwargs["kwargs"]
    assert kwargs["attachment_id"] == body["id"]
    assert dispatched.call_args.kwargs["task_id"] == f"extract-attachment:{body['id']}"


async def test_attachment_status_endpoint(
    client, auth_headers, session_factory
):
    user = await _auth_user(session_factory)
    convo = await _convo(client, auth_headers)
    att_id = await _attachment(
        session_factory,
        status="extracting",
        user=user,
        conversation_id=uuid.UUID(convo["id"]),
    )

    res = await client.get(
        f"/api/chat/{convo['id']}/attachments/{att_id}", headers=auth_headers
    )
    assert res.status_code == 200
    assert res.json()["extraction_status"] == "extracting"

    res = await client.get(
        f"/api/chat/{convo['id']}/attachments/{uuid.uuid4()}", headers=auth_headers
    )
    assert res.status_code == 404


async def _task_attachment(session_factory, *, status, user):
    convo_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Conversation(id=convo_id, user_id=user.id, title="c"))
        await session.commit()
    return await _attachment(
        session_factory, status=status, user=user, conversation_id=convo_id
    )


async def test_extract_attachment_task_completes_idempotently(
    session_factory, create_test_user, monkeypatch
):
    user = await create_test_user("x@example.com", "pass123")
    att_id = await _task_attachment(session_factory, status="extracting", user=user)

    monkeypatch.setattr(
        "app.db.celery_session.get_celery_session_factory",
        lambda: session_factory,
    )
    fake_s3 = MagicMock()
    fake_s3.get_object.return_value = {"Body": io.BytesIO(b"full file body")}
    monkeypatch.setattr(
        "app.domains.connectors.services.s3_client.build_s3_client",
        AsyncMock(return_value=fake_s3),
    )

    assert await tasks_module._extract_attachment(att_id) == "ready"
    async with session_factory() as session:
        att = await session.get(ChatAttachment, att_id)
        assert att.extraction_status == "ready"
        assert att.extracted_text == "full file body"

    assert await tasks_module._extract_attachment(att_id) == "ready"
    fake_s3.get_object.assert_called_once()


async def test_failed_extraction_is_marked_failed_never_ready(
    session_factory, create_test_user, monkeypatch
):
    user = await create_test_user("y@example.com", "pass123")
    att_id = await _task_attachment(session_factory, status="extracting", user=user)

    monkeypatch.setattr(
        "app.db.celery_session.get_celery_session_factory",
        lambda: session_factory,
    )
    monkeypatch.setattr(
        "app.domains.connectors.services.s3_client.build_s3_client",
        AsyncMock(side_effect=RuntimeError("s3 down")),
    )

    with pytest.raises(RuntimeError):
        await tasks_module._extract_attachment(att_id)
    await tasks_module._mark_extraction_failed(att_id)

    async with session_factory() as session:
        att = await session.get(ChatAttachment, att_id)
        assert att.extraction_status == "failed"
        assert att.extracted_text is None


@pytest.fixture
async def chat_runtime(session_factory):
    async with session_factory() as session:
        session.add(AgentSettings(
            slug="hr", name="HR", description="hr", system_prompt="You are HR.",
            tools=[], is_published=True,
        ))
        await session.commit()
    registry = {
        "hr": AgentSpec(slug="hr", name="HR", description="hr",
                        system_prompt="You are HR.", tools=[]),
    }
    runtime = AgentRuntime()
    seed_runtime(
        runtime, registry,
        graph_module.build_graph(
            MemorySaver(), agent_registry=registry,
            agent_settings={"hr": {}},
        ),
    )
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_send_rejected_while_attachment_extracts(
    client, auth_headers, session_factory, chat_runtime
):
    user = await _auth_user(session_factory)
    convo = await _convo(client, auth_headers)
    convo_id = uuid.UUID(convo["id"])
    att_id = await _attachment(
        session_factory, status="extracting", user=user, conversation_id=convo_id
    )

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "summarize it", "agent": "hr",
              "attachment_ids": [str(att_id)]},
    )
    assert res.status_code == 409
    assert "Still processing" in res.json()["detail"]

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Message).where(
                    Message.conversation_id == convo_id,
                    Message.content == "summarize it",
                )
            )
        ).scalars().all()
        assert rows == []


async def test_send_rejected_when_attachment_extraction_failed(
    client, auth_headers, session_factory, chat_runtime
):
    user = await _auth_user(session_factory)
    convo = await _convo(client, auth_headers)
    convo_id = uuid.UUID(convo["id"])
    att_id = await _attachment(
        session_factory, status="failed", user=user, conversation_id=convo_id
    )

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "summarize it", "agent": "hr",
              "attachment_ids": [str(att_id)]},
    )
    assert res.status_code == 422
    assert "Could not extract" in res.json()["detail"]


async def test_extraction_task_is_durable_and_bounded():
    """Retries, late ack and a time ceiling come from the task definition."""
    from app.core.tenant_task import TenantTask

    assert isinstance(tasks_module.extract_attachment_text, TenantTask)
    assert tasks_module.extract_attachment_text.max_retries == 2
    assert tasks_module.extract_attachment_text.acks_late
    assert tasks_module.extract_attachment_text.soft_time_limit == 300


async def test_upload_settings_endpoint_reports_limits(
    client, auth_headers, upload_env
):
    """Any authenticated user can read upload limits before picking files."""
    res = await client.get("/api/chat/upload-settings", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is True
    assert body["max_file_size_mb"] > 0
    assert body["max_files_per_message"] == uploads_module.MAX_ATTACHMENTS_PER_MESSAGE


async def test_upload_settings_endpoint_reports_disabled(
    client, auth_headers
):
    """Without upload configuration the endpoint says disabled."""
    res = await client.get("/api/chat/upload-settings", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["enabled"] is False


async def test_upload_settings_endpoint_requires_auth(client):
    res = await client.get("/api/chat/upload-settings")
    assert res.status_code == 401
