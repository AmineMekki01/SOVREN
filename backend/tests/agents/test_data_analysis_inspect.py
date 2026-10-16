"""The schema-inspect step must run a fixed script (not LLM-authored) and
inject its output into the prompt, once per attachment."""
from unittest.mock import AsyncMock, patch
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.asyncio


async def test_inspect_script_is_deterministic_not_llm_authored():
    from app.domains.agents.graph.builder import build_inspect_script

    script_a = build_inspect_script(["sales"])
    script_b = build_inspect_script(["sales"])
    assert script_a == script_b
    assert "describe(" in script_a
    assert "dtypes" in script_a


async def test_run_schema_inspect_calls_sandbox_with_fixed_script():
    from app.domains.agents.graph.builder import run_schema_inspect

    fake_result = {"stdout": "columns: a, b\nrows: 10", "error": None, "charts": {}, "row_counts": {}, "truncated": {}}
    with patch(
        "app.domains.agents.graph.builder.resolve_s3_upload_client",
        new=AsyncMock(return_value=object()),
    ), patch("app.domains.agents.graph.builder.presigned_get_url", return_value="http://x/get"), patch(
        "app.domains.agents.graph.builder.presigned_put_url", return_value="http://x/put"
    ), patch("app.domains.agents.graph.builder.call_sandbox", new=AsyncMock(return_value=fake_result)) as mock_call:
        summary = await run_schema_inspect([{"id": "x", "filename": "sales.xlsx", "s3_bucket": "b", "s3_key": "k"}])
        assert "columns: a, b" in summary
        mock_call.assert_called_once()


async def test_run_schema_inspect_notes_truncation():
    from app.domains.agents.graph.builder import run_schema_inspect

    fake_result = {
        "stdout": "columns: a, b\nrows: 200000",
        "error": None,
        "charts": {},
        "row_counts": {"sales.xlsx": 200000},
        "truncated": {"sales.xlsx": True},
    }
    with patch(
        "app.domains.agents.graph.builder.resolve_s3_upload_client",
        new=AsyncMock(return_value=object()),
    ), patch("app.domains.agents.graph.builder.presigned_get_url", return_value="http://x/get"), patch(
        "app.domains.agents.graph.builder.presigned_put_url", return_value="http://x/put"
    ), patch("app.domains.agents.graph.builder.call_sandbox", new=AsyncMock(return_value=fake_result)):
        summary = await run_schema_inspect([{"id": "x", "filename": "sales.xlsx", "s3_bucket": "b", "s3_key": "k"}])
        assert "truncated" in summary.lower()
        assert "200,000" in summary


async def test_run_schema_inspect_surfaces_clean_error_when_s3_unconfigured():
    from app.domains.agents.graph.builder import run_schema_inspect

    with patch(
        "app.domains.agents.graph.builder.resolve_s3_upload_client",
        new=AsyncMock(side_effect=RuntimeError("Upload S3 connector is not configured")),
    ):
        summary = await run_schema_inspect([{"id": "x", "filename": "sales.xlsx", "s3_bucket": "b", "s3_key": "k"}])
        assert "not configured" in summary.lower()


@pytest.fixture
def cache_scope(monkeypatch):
    from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.domains.agents.services import dataset_context

    dataset_context._profiles.clear()
    tenant = set_current_tenant(uuid.uuid4())
    context = set_execution_context(ExecutionContext(user_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4())))
    monkeypatch.setattr("app.domains.agents.graph.builder.resolve_s3_upload_client", AsyncMock(return_value=object()))
    monkeypatch.setattr("app.domains.agents.graph.builder.presigned_get_url", lambda *args: "https://example.test/get")
    monkeypatch.setattr("app.domains.agents.graph.builder.presigned_put_url", lambda *args: "https://example.test/put")
    try:
        yield dataset_context
    finally:
        dataset_context._profiles.clear()
        reset_execution_context(context)
        reset_current_tenant(tenant)


async def test_schema_cache_reuses_success_but_isolates_file_version_tenant_and_parser(cache_scope, monkeypatch):
    from app.core.config import settings
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.domains.agents.graph import builder

    execute = AsyncMock(return_value={"stdout": "real columns", "error": None})
    monkeypatch.setattr(builder, "call_sandbox", execute)
    attachment = {"id": "file", "filename": "orders.csv", "s3_bucket": "b", "s3_key": "immutable-v1"}
    assert await builder.run_schema_inspect([attachment]) == "real columns"
    assert await builder.run_schema_inspect([attachment]) == "real columns"
    assert execute.await_count == 1
    await builder.run_schema_inspect([{**attachment, "s3_key": "immutable-v2"}])
    assert execute.await_count == 2
    token = set_current_tenant(uuid.uuid4())
    try:
        await builder.run_schema_inspect([attachment])
        assert execute.await_count == 3
    finally:
        reset_current_tenant(token)
    monkeypatch.setattr(settings, "sandbox_profile_revision", "changed-parser-and-limits")
    await builder.run_schema_inspect([attachment])
    assert execute.await_count == 4


async def test_schema_failures_retry_and_cached_profiles_expire(cache_scope, monkeypatch):
    from app.domains.agents.graph import builder

    execute = AsyncMock(side_effect=[{"error": "temporary failure"}, {"stdout": "real columns"}, {"stdout": "fresh columns"}])
    monkeypatch.setattr(builder, "call_sandbox", execute)
    attachment = {"id": "file", "filename": "orders.csv", "s3_bucket": "b", "s3_key": "immutable"}
    assert "failure" in await builder.run_schema_inspect([attachment])
    assert await builder.run_schema_inspect([attachment]) == "real columns"
    assert await builder.run_schema_inspect([attachment]) == "real columns"
    monkeypatch.setattr(cache_scope, "time", SimpleNamespace(time=lambda: datetime.now(UTC).timestamp() + 601))
    assert await builder.run_schema_inspect([attachment]) == "fresh columns"
    assert execute.await_count == 3


async def test_schema_cache_cannot_outlive_file_retention(cache_scope):
    attachment = {"retention_until": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}
    cache_scope.store_schema("expired", [attachment], "private columns")
    assert cache_scope.cached_schema("expired") is None
