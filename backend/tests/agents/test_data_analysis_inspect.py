"""The schema-inspect step must run a fixed script (not LLM-authored) and
inject its output into the prompt, once per attachment."""
from unittest.mock import AsyncMock, patch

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
