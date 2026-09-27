"""Tests for memory <-> Qdrant projection reconciliation (MEM-01)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.asyncio


def _fake_embeddings():
    emb = AsyncMock()
    emb.aembed_query.return_value = [0.1] * 8
    return emb


def _fake_qdrant(**overrides):
    client = AsyncMock()
    for k, v in overrides.items():
        setattr(client, k, v)
    return client


async def test_create_memory_is_pending_and_enqueues_projection(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import sync_agent_memory_vector

    user = await create_test_user("sync1@example.com", "pass123")
    with patch.object(sync_agent_memory_vector, "apply_async") as enqueue:
        async with session_factory() as session:
            memory = await memory_service.create_memory(
                session, user.id, "chat", "fact", "Likes tea", 0.7, []
            )
            await session.commit()
            memory_id = memory.id

    assert memory.vector_sync_status == "pending"
    assert memory.qdrant_point_id is None
    enqueue.assert_called_once()
    assert str(enqueue.call_args.kwargs["kwargs"]["memory_id"]) == str(memory_id)


async def test_projection_success_marks_synced(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _project_memory_vector

    user = await create_test_user("sync2@example.com", "pass123")
    async with session_factory() as session:
        memory = await memory_service.create_memory(
            session, user.id, "chat", "fact", "Likes tea", 0.7, []
        )
        await session.commit()
        memory_id = memory.id

    qdrant = _fake_qdrant()
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(memory_service, "_get_embeddings", return_value=_fake_embeddings()),
    ):
        outcome = await _project_memory_vector(str(memory_id))

    assert outcome == "synced"
    qdrant.upsert.assert_awaited_once()
    point = qdrant.upsert.call_args.kwargs["points"][0]
    assert str(point.id) == str(memory_id)

    async with session_factory() as session:
        from app.models.agent_memory import AgentMemory
        refreshed = await session.get(AgentMemory, memory_id)
        assert refreshed.vector_sync_status == "synced"
        assert refreshed.vector_sync_attempts == 1
        assert refreshed.vector_sync_error is None
        assert refreshed.qdrant_point_id == str(memory_id)
        assert refreshed.vector_synced_at is not None


async def test_projection_failure_records_error_and_retries(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _project_memory_vector

    user = await create_test_user("sync3@example.com", "pass123")
    async with session_factory() as session:
        memory = await memory_service.create_memory(
            session, user.id, "chat", "fact", "Likes tea", 0.7, []
        )
        await session.commit()
        memory_id = memory.id

    qdrant = _fake_qdrant()
    qdrant.upsert.side_effect = ConnectionError("qdrant down")
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(memory_service, "_get_embeddings", return_value=_fake_embeddings()),
    ):
        outcome = await _project_memory_vector(str(memory_id))

    assert outcome == "retry"
    async with session_factory() as session:
        from app.models.agent_memory import AgentMemory
        refreshed = await session.get(AgentMemory, memory_id)
        assert refreshed.vector_sync_status == "pending"
        assert refreshed.vector_sync_attempts == 1
        assert "qdrant down" in refreshed.vector_sync_error
        assert refreshed.qdrant_point_id is None


async def test_projection_marks_failed_after_max_attempts(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import MEMORY_SYNC_MAX_ATTEMPTS, _project_memory_vector

    user = await create_test_user("sync4@example.com", "pass123")
    async with session_factory() as session:
        memory = await memory_service.create_memory(
            session, user.id, "chat", "fact", "Likes tea", 0.7, []
        )
        memory.vector_sync_attempts = MEMORY_SYNC_MAX_ATTEMPTS - 1
        await session.commit()
        memory_id = memory.id

    qdrant = _fake_qdrant()
    qdrant.upsert.side_effect = RuntimeError("boom")
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(memory_service, "_get_embeddings", return_value=_fake_embeddings()),
    ):
        outcome = await _project_memory_vector(str(memory_id))

    assert outcome == "failed"
    async with session_factory() as session:
        from app.models.agent_memory import AgentMemory
        refreshed = await session.get(AgentMemory, memory_id)
        assert refreshed.vector_sync_status == "failed"


async def test_projection_missing_row_and_idempotent_skip(session_factory):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _project_memory_vector

    qdrant = _fake_qdrant()
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
    ):
        assert await _project_memory_vector("00000000-0000-0000-0000-000000000000") == "missing"
    qdrant.upsert.assert_not_awaited()


async def test_delete_memory_reports_unresolved_and_enqueues(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import delete_memory_vector

    user = await create_test_user("sync5@example.com", "pass123")
    async with session_factory() as session:
        memory = await memory_service.create_memory(
            session, user.id, "chat", "fact", "Likes tea", 0.7, []
        )
        memory.qdrant_point_id = str(memory.id)
        memory.vector_sync_status = "synced"
        await session.commit()
        memory_id = memory.id

    qdrant = _fake_qdrant()
    qdrant.delete.side_effect = ConnectionError("down")
    with (
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(delete_memory_vector, "apply_async") as enqueue,
    ):
        async with session_factory() as session:
            resolved = await memory_service.delete_memory(session, str(memory_id))
            await session.commit()

    assert resolved is False
    enqueue.assert_called_once()

    async with session_factory() as session:
        from app.models.agent_memory import AgentMemory
        assert await session.get(AgentMemory, memory_id) is None


async def test_reconcile_reenqueues_unsynced_rows(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _reconcile_memory_vectors, sync_agent_memory_vector

    user = await create_test_user("sync6@example.com", "pass123")
    async with session_factory() as session:
        m1 = await memory_service.create_memory(session, user.id, "chat", "fact", "a", 0.5, [])
        m2 = await memory_service.create_memory(session, user.id, "chat", "fact", "b", 0.5, [])
        m2.vector_sync_status = "synced"
        m2.qdrant_point_id = str(m2.id)
        await session.commit()
        m1_id = str(m1.id)

    qdrant = _fake_qdrant()
    qdrant.scroll.return_value = ([], None)
    enqueued = []
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(
            sync_agent_memory_vector, "apply_async",
            side_effect=lambda **kw: enqueued.append(kw["kwargs"]["memory_id"]),
        ),
    ):
        await _reconcile_memory_vectors()

    assert enqueued == [m1_id]
    qdrant.scroll.assert_awaited_once()


async def test_reconcile_sweeps_stale_orphans_keeps_young(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _reconcile_memory_vectors

    user = await create_test_user("sync7@example.com", "pass123")
    async with session_factory() as session:
        m = await memory_service.create_memory(session, user.id, "chat", "fact", "a", 0.5, [])
        m.vector_sync_status = "synced"
        m.qdrant_point_id = str(m.id)
        await session.commit()
        live_point = str(m.id)

    stale = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        payload={"created_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
    )
    young = SimpleNamespace(
        id="22222222-2222-2222-2222-222222222222",
        payload={"created_at": datetime.now(UTC).isoformat()},
    )
    live = SimpleNamespace(id=live_point, payload={"created_at": datetime.now(UTC).isoformat()})

    qdrant = _fake_qdrant()
    qdrant.scroll.return_value = ([stale, young, live], None)
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
    ):
        await _reconcile_memory_vectors()

    deleted = qdrant.delete.call_args.kwargs["points_selector"].points
    assert deleted == [stale.id]


async def test_reconcile_rebuild_marks_all_pending_and_enqueues(session_factory, create_test_user):
    from app.domains.agents.services import memory as memory_service
    from app.domains.agents.tasks import _reconcile_memory_vectors, sync_agent_memory_vector

    user = await create_test_user("sync8@example.com", "pass123")
    async with session_factory() as session:
        m = await memory_service.create_memory(session, user.id, "chat", "fact", "a", 0.5, [])
        m.vector_sync_status = "synced"
        m.qdrant_point_id = str(m.id)
        await session.commit()
        m_id = str(m.id)

    qdrant = _fake_qdrant()
    qdrant.scroll.return_value = ([], None)
    enqueued = []
    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=session_factory),
        patch.object(memory_service, "_get_qdrant", return_value=qdrant),
        patch.object(
            sync_agent_memory_vector, "apply_async",
            side_effect=lambda **kw: enqueued.append(kw["kwargs"]["memory_id"]),
        ),
    ):
        await _reconcile_memory_vectors(rebuild=True)

    assert m_id in enqueued
    async with session_factory() as session:
        import uuid
        from app.models.agent_memory import AgentMemory
        refreshed = await session.get(AgentMemory, uuid.UUID(m_id))
        assert refreshed.vector_sync_status == "pending"


async def test_ensure_collection_rejects_schema_mismatch():
    from qdrant_client import models

    from app.domains.agents.services import memory as memory_service

    bad_vectors = models.VectorParams(size=1536, distance=models.Distance.COSINE)
    info = SimpleNamespace(
        config=SimpleNamespace(params=SimpleNamespace(vectors=bad_vectors)),
        payload_schema={},
    )
    client = _fake_qdrant()
    client.get_collections.return_value = SimpleNamespace(
        collections=[SimpleNamespace(name=memory_service.MEMORIES_COLLECTION)]
    )
    client.get_collection.return_value = info

    with patch.object(memory_service, "_get_raw_qdrant", return_value=client):
        with pytest.raises(RuntimeError, match="dimension"):
            await memory_service.ensure_memories_collection()
    client.create_collection.assert_not_awaited()


async def test_drain_background_waits_and_reports_leftover():
    import asyncio

    from app.domains.agents import background
    from app.domains.agents.background import drain_background, spawn_background

    spawn_background(asyncio.sleep(0.01))
    assert await drain_background(timeout=5.0) == 0

    spawn_background(asyncio.sleep(30))
    assert await drain_background(timeout=0.05) == 1
    for t in list(background._BACKGROUND_TASKS):
        t.cancel()
