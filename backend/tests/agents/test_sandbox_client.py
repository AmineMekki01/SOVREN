"""Unit tests for the sandbox-runner HTTP client. Mocks the network call --
no real sandbox-runner needed."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.domains.agents.services.sandbox_client import build_dataframe_refs, call_sandbox

pytestmark = pytest.mark.asyncio


async def test_call_sandbox_returns_parsed_response():
    fake_response = {"stdout": "42\n", "error": None, "charts": {}}
    with patch("app.domains.agents.services.sandbox_client.httpx.AsyncClient") as mock_client_cls:
        # httpx.Response.json()/raise_for_status() are sync methods, but the
        # response object they hang off is returned from an *awaited* call
        # (client.post(...)) -- build it as a plain MagicMock, not AsyncMock,
        # so those sync methods don't themselves become unawaited coroutines.
        mock_response = MagicMock()
        mock_response.json.return_value = fake_response
        mock_response.raise_for_status.return_value = None

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        result = await call_sandbox(code="print(42)", dataframe_refs=[])
        assert result == fake_response


def test_build_dataframe_refs_shape():
    attachments = [{"id": "abc", "filename": "sales.xlsx", "s3_bucket": "b", "s3_key": "k/sales.xlsx"}]
    refs = build_dataframe_refs(attachments, get_url=lambda bucket, key: f"get://{bucket}/{key}", put_url=lambda bucket, key: f"put://{bucket}/{key}")
    assert refs == [{
        "name": "sales.xlsx",
        "source_get_url": "get://b/k/sales.xlsx",
        "cache_get_url": "get://b/k/sales.xlsx.parsed.parquet",
        "cache_put_url": "put://b/k/sales.xlsx.parsed.parquet",
    }]
