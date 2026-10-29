"""Celery app for background tasks (Notion sync, etc.)."""

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown
from app.core.config import settings

celery_app = Celery(
    "app",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.domains.knowledge.sync.notion", "app.domains.knowledge.sync.s3", "app.domains.knowledge.sync.gdrive", "app.domains.chat.tasks", "app.domains.platform.tasks", "app.domains.usage.tasks", "app.domains.evals.tasks", "app.domains.agents.tasks", "app.domains.integrations.tasks.slack", "app.domains.notifications.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,
    worker_prefetch_multiplier=1,
    task_default_queue="interactive",
    task_routes={
        "app.domains.evals.tasks.*": {"queue": "batch"},
        "app.domains.usage.tasks.*": {"queue": "batch"},
        "app.domains.platform.tasks.*": {"queue": "batch"},
        "app.domains.agents.tasks.*": {"queue": "batch"},
        "app.domains.chat.tasks.*": {"queue": "batch"},
        "app.domains.notifications.tasks.*": {"queue": "batch"},
        "app.domains.knowledge.sync.notion.*": {"queue": "batch"},
        "app.domains.knowledge.sync.s3.*": {"queue": "batch"},
        "app.domains.knowledge.sync.gdrive.*": {"queue": "batch"},
    },
    task_annotations={
        "app.domains.evals.tasks.execute_eval_run": {
            "time_limit": 1800,
            "soft_time_limit": 1500,
        },
    },
    beat_schedule={
        "discover-model-catalogue": {
            "task": "app.domains.platform.tasks.sync_model_catalogue",
            "schedule": 86400.0,
        },
        "process-notification-queues": {
            "task": "app.domains.notifications.tasks.process_notification_queues",
            "schedule": 60.0,
        },
        "process-eval-schedules": {
            "task": "app.domains.evals.tasks.process_eval_schedules",
            "schedule": 300.0,
        },
        "decay-stale-memories": {
            "task": "app.domains.agents.tasks.decay_stale_memories",
            "schedule": 604800.0,  # weekly
        },
        "reconcile-memory-vectors": {
            "task": "app.domains.agents.tasks.reconcile_memory_vectors",
            "schedule": 900.0,  # every 15 min
        },
        "purge-old-traces": {
            "task": "app.domains.usage.tasks.purge_old_traces",
            "schedule": 86400.0,  # daily
        },
        "purge-expired-attachments": {
            "task": "app.domains.chat.tasks.purge_expired_attachments",
            "schedule": 3600.0,
        },
    },
)


@worker_process_init.connect
def init_worker_process(**kwargs):
    """Dispose SQLAlchemy engine so each worker gets its own connection pool."""
    from app.db.session import engine

    engine.dispose()


@worker_process_shutdown.connect
def shutdown_worker_process(**kwargs):
    """Close worker connection pools on their persistent event loop."""
    from app.db.celery_session import dispose_celery_engine, run_async

    async def _shutdown():
        from app.domains.agents.services.memory import close_memory_embeddings
        from app.domains.knowledge.services import rag

        await close_memory_embeddings()
        if rag._rag_instance is not None:
            service = rag._rag_instance
            await service.close()
            rag._reset_rag_service(service)
        await dispose_celery_engine()

    try:
        run_async(_shutdown())
    except Exception:
        pass
