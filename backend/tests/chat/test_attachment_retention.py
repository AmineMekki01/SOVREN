"""Attachment retention is deliberately database-only for tenant-owned S3."""

import inspect

import app.domains.chat.tasks as tasks


def test_retention_task_does_not_import_or_use_an_s3_client():
    source = inspect.getsource(tasks)
    assert "delete_object" not in source
    assert "build_s3_client" not in source
