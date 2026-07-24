"""Guards the eval-run task's extended time limit."""
from app.celery_app import celery_app


def test_execute_eval_run_has_extended_time_limits():
    annotation = celery_app.conf.task_annotations["app.domains.evals.tasks.execute_eval_run"]

    assert annotation["time_limit"] > celery_app.conf.task_time_limit
    assert annotation["soft_time_limit"] < annotation["time_limit"]
