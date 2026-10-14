"""Guards the eval-run task's extended time limit."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.celery_app import celery_app


def test_execute_eval_run_has_extended_time_limits():
    annotation = celery_app.conf.task_annotations["app.domains.evals.tasks.execute_eval_run"]

    assert annotation["time_limit"] > celery_app.conf.task_time_limit
    assert annotation["soft_time_limit"] < annotation["time_limit"]


@pytest.mark.asyncio
async def test_worker_shutdown_closes_embedding_pools_on_its_persistent_loop(monkeypatch):
    from app.celery_app import shutdown_worker_process
    from app.db import celery_session
    from app.domains.agents.services import memory
    from app.domains.knowledge.services import rag

    coroutines = []
    run_async = MagicMock(side_effect=coroutines.append)
    close_memory = AsyncMock()
    dispose_db = AsyncMock()
    service = MagicMock()
    service.close = AsyncMock()
    monkeypatch.setattr(celery_session, "run_async", run_async)
    monkeypatch.setattr(celery_session, "dispose_celery_engine", dispose_db)
    monkeypatch.setattr(memory, "close_memory_embeddings", close_memory)
    monkeypatch.setattr(rag, "_rag_instance", service)

    shutdown_worker_process()
    run_async.assert_called_once()
    await coroutines[0]
    close_memory.assert_awaited_once()
    service.close.assert_awaited_once()
    dispose_db.assert_awaited_once()
    assert rag._rag_instance is None
