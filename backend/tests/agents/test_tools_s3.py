"""Tests for the connector-bound S3 tools (list/get/put)."""

import io
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

pytestmark = pytest.mark.asyncio


def _target(client, bucket="acme-reports", prefixes=None):
    """Patch _resolve_s3_target to return a fake client/bucket/scope lists."""
    return patch(
        "app.domains.agents.tools_s3._resolve_s3_target",
        AsyncMock(return_value=(client, bucket, [prefixes] if prefixes else [], None)),
    )


def _failed_target(error="connector_not_found"):
    return patch(
        "app.domains.agents.tools_s3._resolve_s3_target",
        AsyncMock(return_value=(None, "", [], error)),
    )


async def test_list_objects_returns_keys_inside_scope():
    from app.domains.agents.tools_s3 import _list_objects

    client = MagicMock()
    client.list_objects_v2.return_value = {
        "IsTruncated": False,
        "Contents": [
            {"Key": "exports/q1.csv", "Size": 10, "LastModified": datetime(2026, 1, 1, tzinfo=UTC)},
            {"Key": "exports/q2.csv", "Size": 20, "LastModified": None},
        ],
    }
    with _target(client, prefixes=["exports/"]):
        result = json.loads(await _list_objects("acme-s3", "exports", None))

    assert result["ok"] is True
    assert result["bucket"] == "acme-reports"
    assert result["prefix"] == "exports/"
    assert [o["key"] for o in result["objects"]] == ["exports/q1.csv", "exports/q2.csv"]
    client.list_objects_v2.assert_called_once_with(Bucket="acme-reports", Prefix="exports/", MaxKeys=200)


async def test_list_objects_rejects_prefix_outside_scope():
    from app.domains.agents.tools_s3 import _list_objects

    client = MagicMock()
    with _target(client, prefixes=["exports/"]):
        result = json.loads(await _list_objects("acme-s3", "private", None))
        # A traversal attempt normalises away and still fails the scope check.
        result_traversal = json.loads(await _list_objects("acme-s3", "exports/../private", None))

    assert result == {"ok": False, "error": "key_not_allowed"}
    assert result_traversal == {"ok": False, "error": "key_not_allowed"}
    client.list_objects_v2.assert_not_called()


async def test_list_objects_reports_missing_connector():
    from app.domains.agents.tools_s3 import _list_objects

    with _failed_target():
        result = json.loads(await _list_objects("gone", "exports", None))

    assert result == {"ok": False, "error": "connector_not_found"}


async def test_get_object_returns_text_and_truncates():
    from app.domains.agents.tools_s3 import _get_object

    body = io.BytesIO(b"a" * 10 + b"rest")
    client = MagicMock()
    client.get_object.return_value = {
        "Body": body, "ContentType": "text/plain; charset=utf-8", "ContentLength": 14,
    }
    with _target(client):
        result = json.loads(await _get_object("acme-s3", "reports/q3.txt", 10))

    assert result["ok"] is True
    assert result["content"] == "a" * 10
    assert result["truncated"] is True
    assert result["size_bytes"] == 14


async def test_get_object_marks_binary_without_content():
    from app.domains.agents.tools_s3 import _get_object

    client = MagicMock()
    client.get_object.return_value = {
        "Body": io.BytesIO(b"\x89PNG\x00"), "ContentType": "image/png", "ContentLength": 6,
    }
    with _target(client):
        result = json.loads(await _get_object("acme-s3", "logo.png", None))

    assert result["ok"] is True
    assert result["binary"] is True
    assert result["content"] is None


async def test_get_object_maps_no_such_key_to_not_found():
    from app.domains.agents.tools_s3 import _get_object
    from botocore.exceptions import ClientError

    client = MagicMock()
    client.get_object.side_effect = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "nope"}}, "GetObject",
    )
    with _target(client):
        result = json.loads(await _get_object("acme-s3", "missing.txt", None))

    assert result == {"ok": False, "error": "not_found"}


async def test_put_object_writes_and_rejects_out_of_scope_key():
    from app.domains.agents.tools_s3 import _put_object

    client = MagicMock()
    client.put_object.return_value = {"ETag": '"abc123"'}
    with _target(client, prefixes=["exports/"]):
        ok = json.loads(await _put_object("acme-s3", "exports/summary.txt", "hello", None))
        bad = json.loads(await _put_object("acme-s3", "private/key.txt", "x", None))

    assert ok["ok"] is True
    assert ok["key"] == "exports/summary.txt"
    assert ok["etag"] == '"abc123"'
    call_kwargs = client.put_object.call_args.kwargs
    assert call_kwargs["Bucket"] == "acme-reports"
    assert call_kwargs["Body"] == b"hello"
    assert bad == {"ok": False, "error": "key_not_allowed"}


async def test_put_object_rejects_empty_and_oversized_content():
    from app.domains.agents.tools_s3 import _put_object

    client = MagicMock()
    with _target(client):
        empty = json.loads(await _put_object("acme-s3", "a.txt", "", None))
        huge = json.loads(await _put_object("acme-s3", "a.txt", "x" * (1024 * 1024 + 1), None))

    assert empty == {"ok": False, "error": "empty_content"}
    assert huge == {"ok": False, "error": "too_large"}
    client.put_object.assert_not_called()


async def test_resolve_target_uses_tool_scope_bucket_for_credentials_only_connector():
    """A connector with no config.bucket (e.g. an uploads connector) takes
    the bucket from the tool definition's resource_scope."""
    from app.domains.agents.tools_s3 import _resolve_s3_target

    connector = MagicMock()
    connector.config = None
    session = AsyncMock()
    session.scalar = AsyncMock(return_value=connector)
    session_ctx = MagicMock()
    session_ctx.__aenter__ = AsyncMock(return_value=session)
    session_ctx.__aexit__ = AsyncMock(return_value=None)

    with patch("app.domains.agents.tools_s3.tenant_scoped_session", return_value=session_ctx), \
         patch("app.domains.agents.tools_s3.get_current_tenant", return_value="t1"), \
         patch("app.domains.agents.tools_s3.get_connector_credentials",
               return_value={"access_key": "ak", "secret_key": "sk"}), \
         patch("app.domains.agents.tools_s3.get_s3_client", return_value=MagicMock()):
        client, bucket, scopes, error = await _resolve_s3_target(
            "s3-conn-minio", {"bucket": "tool-bucket", "allowed_prefixes": ["exports/"]},
        )

    assert error is None
    assert bucket == "tool-bucket"
    assert scopes == [[], ["exports/"]]


async def test_resolve_target_rejects_tool_bucket_conflicting_with_connector():
    from app.domains.agents.tools_s3 import _resolve_s3_target

    connector = MagicMock()
    connector.config = {"bucket": "conn-bucket"}
    session = AsyncMock()
    session.scalar = AsyncMock(return_value=connector)
    session_ctx = MagicMock()
    session_ctx.__aenter__ = AsyncMock(return_value=session)
    session_ctx.__aexit__ = AsyncMock(return_value=None)

    with patch("app.domains.agents.tools_s3.tenant_scoped_session", return_value=session_ctx), \
         patch("app.domains.agents.tools_s3.get_current_tenant", return_value="t1"):
        _, _, _, error = await _resolve_s3_target("acme-s3", {"bucket": "other-bucket"})

    assert error == "bucket_scope_conflict"


async def test_tool_level_prefixes_narrow_connector_scope():
    """A tool's resource_scope prefixes apply on top of the connector's."""
    from app.domains.agents.tools_s3 import _put_object

    client = MagicMock()
    client.put_object.return_value = {"ETag": '"e"'}
    with patch(
        "app.domains.agents.tools_s3._resolve_s3_target",
        AsyncMock(return_value=(client, "acme-reports", [["exports/"], ["exports/reports/"]], None)),
    ):
        ok = json.loads(await _put_object("acme-s3", "exports/reports/a.txt", "x", None))
        denied = json.loads(await _put_object("acme-s3", "exports/other/a.txt", "x", None))

    assert ok["ok"] is True
    assert denied == {"ok": False, "error": "key_not_allowed"}


async def test_make_s3_tool_binds_connector_and_names_by_slug():
    from app.domains.agents.tools_s3 import make_s3_tool

    client = MagicMock()
    client.list_objects_v2.return_value = {"IsTruncated": False, "Contents": []}
    tool = make_s3_tool("acme-reports", "acme-s3", "List reports.", "s3_list_objects")

    assert tool.name == "acme_reports"
    with _target(client):
        result = json.loads(await tool.ainvoke({"prefix": "exports"}))

    assert result["ok"] is True
