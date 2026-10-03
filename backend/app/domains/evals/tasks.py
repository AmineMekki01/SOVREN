"""Celery task: execute an agent evaluation run asynchronously."""

import logging
import uuid

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.execution_context import (
    flush_usage,
    new_turn_context,
    reset_execution_context,
    set_execution_context,
)
from app.db.celery_session import run_async, tenant_scoped_session
from app.models import (
    AgentEvalRun, AgentEvalResult, AgentEvalSchedule, AgentEvalTest, AgentEvalTestSet,
    AgentSettings,
)
from app.domains.agents.runtime.llm import resolve_eval_judge_model
from app.domains.evals.services.assertions import evaluate_deterministic_assertions
from app.domains.evals.services.runner import (
    hash_agent_config,
    hash_eval_test_snapshot,
    run_single_test,
    snapshot_agent_config,
)
from app.core.errors import ErrorCode, classify_exception
from app.core.tenant_task import TenantTask
from app.domains.chat.services.credits import (
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)

logger = logging.getLogger(__name__)

_DEPENDENCY_ERROR_CODES = {
    ErrorCode.PROVIDER_UNAVAILABLE,
    ErrorCode.KNOWLEDGE_UNAVAILABLE,
    ErrorCode.CREDIT_EXHAUSTED,
    ErrorCode.RUN_TIMED_OUT,
}


@celery_app.task(bind=True, base=TenantTask, max_retries=3)
def execute_eval_run(self, run_id: str, test_set_ids: list[str] | None = None, tenant_id: str | None = None):
    """Execute an agent evaluation run in a background Celery task."""
    try:
        run_async(_run_evaluation(run_id, test_set_ids))
    except Exception as exc:
        raise self.retry(
            exc=exc, countdown=min(60 * (2 ** self.request.retries), 600)
        )


async def _run_evaluation(run_id: str, test_set_ids: list[str] | None = None):
    from datetime import datetime, timezone

    from app.domains.agents.graph.builder import build_graph
    from app.domains.agents.runtime.loader import compile_graph_config, load_graph_config_data
    from app.domains.evals.services.runner import EvalJudgeError

    ctx_token = None
    reserved_credit_eur = None
    try:
        async with tenant_scoped_session() as db:
            run = await db.get(AgentEvalRun, uuid.UUID(run_id))
            if run is None:
                logger.error("Eval run %s not found", run_id)
                return
            if run.status == "cancelled":
                return

            agent = await db.get(AgentSettings, run.agent_id)
            if agent is None:
                logger.error("Agent %s not found for eval run %s", run.agent_id, run_id)
                run.status = "failed"
                run.error_code = ErrorCode.AGENT_UNAVAILABLE.value
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return

            turn_ctx = await new_turn_context(
                db=None,
                tenant_id=run.tenant_id,
                channel="evaluation",
                actor_type="evaluation",
                actor_id=run.created_by,
                run_id=run_id,
                agent_slug=agent.slug,
            )
            ctx_token = set_execution_context(turn_ctx)

            judge_model = await resolve_eval_judge_model()
            run.judge_model = judge_model

            use_draft = agent.draft_config is not None and len(agent.draft_config) > 0
            run.status = "running"
            run.error_code = None
            run.started_at = datetime.now(timezone.utc)

            graph_data = run.config_snapshot
            if graph_data is None:
                graph_data = await load_graph_config_data(
                    db, slug=agent.slug if use_draft else None
                )
                run.config_source = "draft" if use_draft else "published"
                run.config_hash = hash_agent_config(
                    agent.draft_config if use_draft else await snapshot_agent_config(db, agent)
                )
            if not use_draft:
                run.agent_version_id = agent.published_version_id
            await db.commit()

            tests = run.test_snapshot
            if tests is None:
                tests = await snapshot_eval_tests(
                    db,
                    agent_id=run.agent_id,
                    test_set_ids=test_set_ids,
                )
                run.test_snapshot = tests
                run.test_hash = hash_eval_test_snapshot(tests)
                await db.commit()
            elif run.test_hash != hash_eval_test_snapshot(tests):
                run.status = "failed"
                run.error_code = "test_snapshot_hash_mismatch"
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return

            if not tests:
                run.status = "completed"
                run.error_code = None
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return

            registry, settings_map, workflows = compile_graph_config(graph_data)
            agent_spec = registry.get(agent.slug)
            generation_model = settings_map.get(agent.slug, {}).get("model") or (
                agent_spec.default_model if agent_spec else None
            )
            if generation_model:
                router_calls = int(bool(agent_spec and agent_spec.is_router))
                orchestrator_calls = int(bool(agent_spec and agent_spec.is_orchestrator))
                search_calls = len(tests) if agent_spec and "web_search" in (agent_spec.tools or []) else 0
                estimate_eur = estimate_reservation_eur(
                    generation_model,
                    mode="deep",
                    calls=len(tests) * (1 + router_calls + orchestrator_calls),
                    web_search_calls=search_calls,
                ) + estimate_reservation_eur(
                    judge_model,
                    mode="deep",
                    calls=len(tests) * 3,
                )
            else:
                estimate_eur = 0.0
            credit_check = await check_and_reserve_credit(run.tenant_id, estimate_eur)
            if credit_check.hard_blocked:
                run.status = "failed"
                run.error_code = ErrorCode.CREDIT_EXHAUSTED.value
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
                return
            reserved_credit_eur = credit_check.reserved_eur

            graph = build_graph(
                checkpointer=None,
                agent_registry=registry,
                agent_settings=settings_map,
                workflows=workflows,
            )

            existing_results = (
                await db.scalars(
                    select(AgentEvalResult.test_id).where(AgentEvalResult.run_id == run.id)
                )
            ).all()
            done_test_ids = {str(tid) for tid in existing_results}

            for test in tests:
                test_id = uuid.UUID(str(test["id"]))
                await db.refresh(run)
                if run.status == "cancelled":
                    logger.info("Eval run %s cancelled, stopping", run_id)
                    break
                if str(test_id) in done_test_ids:
                    continue
                logger.info("Evaluating test %s for agent %s", test_id, agent.slug)

                result_status = "completed"
                result_error = None
                try:
                    eval_result = await run_single_test(
                        graph=graph,
                        agent_slug=agent.slug,
                        question=test["question"],
                        expected_answer=test["expected_answer"],
                        judge_model=judge_model,
                    )
                except EvalJudgeError as exc:
                    result_status = "judge_failed"
                    result_error = f"judge metric failed: {exc}"
                    eval_result = exc.partial_result
                except Exception as exc:
                    public = classify_exception(exc)
                    result_status = (
                        "dependency_failed"
                        if public.code in _DEPENDENCY_ERROR_CODES
                        else "generation_failed"
                    )
                    result_error = public.code.value
                    eval_result = None
                if eval_result is None:
                    logger.warning(
                        "Eval test %s %s: %s", test_id, result_status, result_error
                    )
                    eval_result = {
                        "actual_answer": None,
                        "retrieved_contexts": [],
                        "metrics": {},
                        "details": {},
                        "score": None,
                        "duration_ms": 0,
                        "trace_url": None,
                    }

                if eval_result is not None and result_status in ("completed", "judge_failed"):
                    assertion_metrics, assertion_details = evaluate_deterministic_assertions(
                        test.get("assertions"),
                        answer=eval_result["actual_answer"] or "",
                        tool_calls=eval_result.get("tool_calls", []),
                        sources=eval_result.get("sources", []),
                    )
                    eval_result["metrics"].update(assertion_metrics)
                    if assertion_details:
                        eval_result["details"] = {
                            **(eval_result.get("details") or {}),
                            "assertions": assertion_details,
                        }

                thresholds = run.thresholds or {}
                metric_passes: dict[str, bool] = {}
                for metric_name, value in eval_result.get("metrics", {}).items():
                    threshold = 1.0 if metric_name.startswith("assert_") else thresholds.get(metric_name, 0.5)
                    metric_passes[metric_name] = value >= threshold

                passed = (
                    all(metric_passes.values()) if metric_passes else False
                ) if result_status == "completed" else None

                logger.info(
                    "Test %s status=%s score=%s passed=%s metric_passes=%s",
                    test_id, result_status, eval_result["score"], passed, metric_passes,
                )

                res = AgentEvalResult(
                    run_id=run.id,
                    test_id=test_id,
                    actual_answer=eval_result["actual_answer"],
                    retrieved_contexts=eval_result["retrieved_contexts"],
                    metrics=eval_result["metrics"],
                    metric_passes=metric_passes,
                    details=eval_result.get("details"),
                    score=eval_result["score"],
                    passed=passed,
                    status=result_status,
                    error=result_error,
                    duration_ms=eval_result["duration_ms"],
                    trace_url=eval_result.get("trace_url"),
                )
                db.add(res)
                try:
                    await db.commit()
                except Exception:
                    await db.rollback()
                    logger.info(
                        "Result for run %s test %s already recorded - skipping",
                        run_id, test_id,
                    )
                done_test_ids.add(str(test_id))

            await db.refresh(run)
            if run.status != "cancelled":
                run.status = "completed"
                run.error_code = None
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()

            agent_after = await db.get(AgentSettings, run.agent_id)
            if agent_after:
                logger.info("Agent %s is_published=%s after eval run", agent_after.slug, agent_after.is_published)

    except Exception as exc:
        public = classify_exception(exc)
        logger.exception("Eval run %s failed", run_id)
        async with tenant_scoped_session() as db:
            run = await db.get(AgentEvalRun, uuid.UUID(run_id))
            if run:
                run.status = "failed"
                run.error_code = public.code.value
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
        if public.retryable:
            raise
    finally:
        await flush_usage()
        if reserved_credit_eur is not None:
            await release_tenant_credit_reservation(run.tenant_id, reserved_credit_eur)
        if ctx_token is not None:
            reset_execution_context(ctx_token)


@celery_app.task
def process_eval_schedules():
    """Dispatcher: fan out schedule processing per active tenant."""
    async def _dispatch():
        from app.db.celery_session import iter_active_tenant_ids
        for tid in await iter_active_tenant_ids():
            process_eval_schedules_for_tenant.delay(tenant_id=str(tid))

    run_async(_dispatch())


@celery_app.task(base=TenantTask)
def process_eval_schedules_for_tenant(tenant_id: str):
    """Check one tenant's enabled eval schedules and trigger due runs."""
    run_async(_process_eval_schedules(tenant_id))


def _advance_schedule(base, frequency: str, interval: int):
    """Next fire time after `base`. Months and years use real calendar
    arithmetic (clamping to the target month's last day) instead of
    fixed-length day approximations."""
    import calendar
    from datetime import timedelta

    if frequency == "minutes":
        return base + timedelta(minutes=interval)
    if frequency == "hours":
        return base + timedelta(hours=interval)
    if frequency == "weeks":
        return base + timedelta(weeks=interval)
    if frequency == "months":
        month_index = base.month - 1 + interval
        year = base.year + month_index // 12
        month = month_index % 12 + 1
        day = min(base.day, calendar.monthrange(year, month)[1])
        return base.replace(year=year, month=month, day=day)
    if frequency == "years":
        year = base.year + interval
        day = min(base.day, calendar.monthrange(year, base.month)[1])
        return base.replace(year=year, day=day)
    return base + timedelta(days=interval)


async def snapshot_eval_tests(db, *, agent_id, test_set_ids=None) -> list[dict]:
    """Capture the selected test cases as JSON-safe values in stable order."""
    stmt = (
        select(AgentEvalTest)
        .join(AgentEvalTestSet, AgentEvalTest.test_set_id == AgentEvalTestSet.id)
        .where(AgentEvalTestSet.agent_id == agent_id)
    )
    if test_set_ids:
        set_ids = [uuid.UUID(str(set_id)) for set_id in test_set_ids]
        stmt = stmt.where(AgentEvalTestSet.id.in_(set_ids))
    stmt = stmt.order_by(AgentEvalTest.created_at, AgentEvalTest.id)
    result = await db.execute(stmt)
    tests = result.scalars().all()
    return [
        {
            "id": str(test.id),
            "test_set_id": str(test.test_set_id),
            "question": test.question,
            "expected_answer": test.expected_answer,
            "assertions": getattr(test, "assertions", None) or {},
        }
        for test in tests
    ]


async def create_eval_run(
    db, *, agent, name, thresholds, created_by, test_set_ids=None
) -> AgentEvalRun:
    """Persist agent and test snapshots before the run is queued."""
    from app.domains.agents.runtime.loader import load_graph_config_data

    use_draft = bool(agent.draft_config)
    config_snapshot = await load_graph_config_data(db, slug=agent.slug)
    test_snapshot = await snapshot_eval_tests(
        db, agent_id=agent.id, test_set_ids=test_set_ids
    )
    run = AgentEvalRun(
        agent_id=agent.id,
        name=name,
        status="pending",
        thresholds=thresholds,
        created_by=created_by,
        config_source="draft" if use_draft else "published",
        config_hash=hash_agent_config(config_snapshot),
        config_snapshot=config_snapshot,
        test_hash=hash_eval_test_snapshot(test_snapshot),
        test_snapshot=test_snapshot,
        agent_version_id=None if use_draft else agent.published_version_id,
    )
    db.add(run)
    return run


async def _process_eval_schedules(tenant_id: str):
    from datetime import datetime, timezone

    async with tenant_scoped_session() as db:
        stmt = select(AgentEvalSchedule).where(AgentEvalSchedule.enabled == True)  # noqa: E712
        result = await db.execute(stmt)
        schedules = result.scalars().all()

        now = datetime.now(timezone.utc)

        for schedule in schedules:
            try:
                base = schedule.last_triggered_at or schedule.start_date
                if base.tzinfo is None:
                    base = base.replace(tzinfo=timezone.utc)

                start = schedule.start_date
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                if now < start:
                    continue

                if schedule.end_date:
                    end = schedule.end_date
                    if end.tzinfo is None:
                        end = end.replace(tzinfo=timezone.utc)
                    if now > end:
                        continue

                if schedule.last_triggered_at is None:
                    next_run = start
                else:
                    next_run = _advance_schedule(base, schedule.frequency, schedule.interval)

                if next_run <= now:
                    agent = await db.get(AgentSettings, schedule.agent_id)
                    if agent is None:
                        continue

                    test_set_ids = schedule.test_set_ids if schedule.test_set_ids else None
                    run = await create_eval_run(
                        db,
                        agent=agent,
                        name=f"{schedule.name} (scheduled)",
                        thresholds=schedule.thresholds,
                        created_by="scheduler",
                        test_set_ids=test_set_ids,
                    )
                    schedule.last_triggered_at = now
                    await db.commit()
                    await db.refresh(run)

                    try:
                        execute_eval_run.delay(str(run.id), test_set_ids, tenant_id=tenant_id)
                    except Exception:
                        logger.exception(
                            "Failed to enqueue scheduled eval run %s", run.id
                        )
                        run.status = "failed"
                        run.error_code = ErrorCode.INTERNAL_ERROR.value
                        await db.commit()
                        continue
                    logger.info("Triggered scheduled eval run %s for agent %s", run.id, agent.slug)
            except Exception:
                logger.exception("Failed to process eval schedule %s", schedule.id)
