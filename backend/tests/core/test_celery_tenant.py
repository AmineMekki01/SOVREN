import uuid


def test_tenant_task_sets_context():
    from app.celery_app import celery_app
    from app.core.tenant_task import TenantTask
    from app.core.tenant_context import get_current_tenant

    seen = {}

    @celery_app.task(base=TenantTask, bind=True, name="test.probe_ctx")
    def _probe(self, tenant_id=None):
        seen["tid"] = get_current_tenant()

    tid = uuid.uuid4()
    _probe(tenant_id=str(tid))
    assert seen["tid"] == tid


def test_tenant_task_without_id_runs():
    from app.celery_app import celery_app
    from app.core.tenant_task import TenantTask

    @celery_app.task(base=TenantTask, bind=True, name="test.probe_noid")
    def _probe(self, **kwargs):
        return "ok"

    assert _probe() == "ok"


def test_task_modules_import():
    import app.domains.agents.tasks as mm
    import app.domains.chat.tasks as ret
    import app.domains.evals.tasks as ev

    assert hasattr(mm, "decay_stale_memories_for_tenant")
    assert hasattr(ret, "purge_expired_attachments_for_tenant")
    assert hasattr(ev, "process_eval_schedules_for_tenant")


def test_batch_queue_routing():
    from app.celery_app import celery_app
    routes = celery_app.conf.task_routes
    assert routes["app.domains.evals.tasks.*"]["queue"] == "batch"
    assert celery_app.conf.task_default_queue == "interactive"


def test_attachment_retention_dispatcher_is_scheduled_hourly():
    from app.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule["purge-expired-attachments"]
    assert schedule["task"] == "app.domains.chat.tasks.purge_expired_attachments"
    assert schedule["schedule"] == 3600.0


def test_tenant_task_applies_tenant_runtime(monkeypatch):
    """A background job must run with its own tenant's trace policy, not
    another tenant's and not a process-global default."""
    from app.celery_app import celery_app
    from app.core.tenant_settings_cache import TenantRuntime
    from app.core.tracing import get_tracing_mode
    from app.core.tenant_task import TenantTask

    monkeypatch.setattr(
        "app.core.tenant_task._load_tenant_runtime",
        lambda tid: TenantRuntime(tracing_mode="off"),
    )
    seen = {}

    @celery_app.task(base=TenantTask, bind=True, name="test.probe_runtime")
    def _probe(self, tenant_id=None):
        seen["mode"] = get_tracing_mode()

    _probe(tenant_id=str(uuid.uuid4()))
    assert seen["mode"] == "off"
    # And the contextvar is reset afterwards, so the next task starts clean.
    assert get_tracing_mode() == "full"


def test_tenant_task_runtime_lookup_failure_masks_tracing(monkeypatch):
    """A failed runtime lookup must never widen privacy: the task runs
    masked, not in the 'full' process default."""
    from app.celery_app import celery_app
    from app.core.tracing import get_tracing_mode
    from app.core.tenant_task import TenantTask

    monkeypatch.setattr("app.core.tenant_task._load_tenant_runtime", lambda tid: None)
    seen = {}

    @celery_app.task(base=TenantTask, bind=True, name="test.probe_runtime_fail")
    def _probe(self, tenant_id=None):
        seen["mode"] = get_tracing_mode()

    _probe(tenant_id=str(uuid.uuid4()))
    assert seen["mode"] == "masked"
    # And the contextvar is reset afterwards, so the next task starts clean.
    assert get_tracing_mode() == "full"
