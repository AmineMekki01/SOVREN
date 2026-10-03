"""S3 object tools bound to a tenant-configured S3 connector.

The bucket and allowed_prefixes may live on the connector's config (an
outer bound for every tool bound to it) and/or the tool definition's
resource_scope (a per-tool bound for credentials-only connectors). Neither
is reachable from tool arguments, so a prompt or workflow input can only
name a key inside the resolved scope and can never redirect operations to
another bucket. AWS IAM on the secret's access key remains the outer bound
(a read-only key makes the put tool fail with AccessDenied even if bound).

All three handlers return a JSON object: {"ok": true, ...} on success or
{"ok": false, "error": <code>} on failure, so workflow conditional edges can
branch on the outcome the same way they do for send_email.
"""

import asyncio
import json
import logging
import posixpath
from typing import Any

from langchain_core.tools import StructuredTool

from app.core.execution_context import current_context
from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.domains.connectors.services.credentials import get_connector_credentials
from app.clients.s3 import get_s3_client
from app.models import Connector

from sqlalchemy import select

logger = logging.getLogger(__name__)

_MAX_LIST_KEYS = 500
_MAX_GET_CHARS = 256 * 1024
_MAX_PUT_CHARS = 1024 * 1024
_OP_TIMEOUT_SECONDS = 30.0


def _log_op(ok: bool, op: str, bucket: str, key: str) -> None:
    """Audit line for every S3 op: bucket+key, never credentials."""
    ctx = current_context()
    logger.info(
        "s3_tool op=%s ok=%s bucket=%s key=%s tenant=%s agent=%s run=%s",
        op, ok, bucket, key,
        ctx.tenant_id if ctx else None,
        ctx.agent_slug if ctx else None,
        ctx.trace_id if ctx else None,
    )


def _normalise_key(raw: str | None) -> str | None:
    """Canonicalise an S3 key, rejecting shapes that could escape an
    allowed-prefix scope. S3 has a flat namespace, but a naive startswith
    check is bypassable ('exports/../private' literally starts with
    'exports/'), so the key is normalised first."""
    if not raw or "\\" in raw or "\x00" in raw:
        return None
    key = posixpath.normpath("/" + raw.strip()).lstrip("/")
    if not key or key == "." or any(part == ".." for part in key.split("/")):
        return None
    return key


def _normalise_prefixes(raw: Any) -> list[str]:
    """Canonical 'a/b/' folder prefixes. Empty list means the whole bucket."""
    prefixes: list[str] = []
    for item in raw or []:
        norm = _normalise_key(str(item))
        if norm:
            prefixes.append(norm.rstrip("/") + "/")
    return prefixes


def _is_allowed(key: str, *prefix_lists: list[str]) -> bool:
    """A key is in scope only when it passes every configured prefix list."""
    return all(not prefixes or any(key.startswith(p) for p in prefixes) for prefixes in prefix_lists)


async def _resolve_s3_target(
    connector_slug: str, resource_scope: dict | None = None,
) -> tuple[Any, str, list[list[str]], str | None]:
    """Look up the tenant-scoped S3 connector and return
    (client, bucket, prefix_scope_lists, error_code). error_code is None on
    success; the connector can only be resolved for the current tenant, so a
    slug pointing at another tenant reads as not-found. The bucket comes
    from the connector's config when set, otherwise the tool definition's
    resource_scope (a credentials-only connector, e.g. one used for chat
    uploads, needs the tool to name its bucket). Prefix scope lists from
    both levels apply: a tool can only narrow inside its connector's scope.
    """
    tenant_id = get_current_tenant()
    if tenant_id is None:
        return None, "", [], "connector_not_found"
    async with tenant_scoped_session() as session:
        connector = await session.scalar(
            select(Connector).where(
                Connector.connector_type == "s3",
                Connector.slug == connector_slug,
                Connector.tenant_id == tenant_id,
            )
        )
    if connector is None:
        return None, "", [], "connector_not_found"
    config = connector.config or {}
    scope = resource_scope or {}
    conn_bucket = str(config.get("bucket") or "").strip()
    tool_bucket = str(scope.get("bucket") or "").strip()
    if conn_bucket and tool_bucket and conn_bucket != tool_bucket:
        # The connector pins the place; a tool may narrow but never move it.
        return None, "", [], "bucket_scope_conflict"
    bucket = conn_bucket or tool_bucket
    if not bucket:
        return None, "", [], "bucket_not_configured"
    creds = get_connector_credentials(connector)
    if not creds.get("access_key") or not creds.get("secret_key"):
        return None, "", [], "connector_credentials_invalid"
    scopes = [
        _normalise_prefixes(config.get("allowed_prefixes")),
        _normalise_prefixes(scope.get("allowed_prefixes")),
    ]
    return get_s3_client(creds), bucket, scopes, None


def _s3_error_code(exc: Exception) -> str:
    """Map a botocore failure to a stable error code without leaking request
    internals into the tool result."""
    code = getattr(exc, "response", {}).get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""
    if code in ("NoSuchKey", "NoSuchBucket", "404"):
        return "not_found"
    if code in ("AccessDenied", "403"):
        return "access_denied"
    return "s3_error"


async def _list_objects(connector_slug: str, prefix: str | None, max_keys: int | None, resource_scope: dict | None = None) -> str:
    client, bucket, scopes, error = await _resolve_s3_target(connector_slug, resource_scope)
    if error is not None:
        return json.dumps({"ok": False, "error": error})
    norm_prefix = _normalise_key(prefix) if prefix else ""
    if prefix and norm_prefix is None:
        return json.dumps({"ok": False, "error": "key_not_allowed"})
    # Folder semantics: listing 'exports/reports' means everything under
    # 'exports/reports/'. The folder must sit inside every configured
    # allowed-prefix list; listing a parent of an allowed prefix would
    # reveal sibling names outside the declared scope.
    list_prefix = norm_prefix + "/" if norm_prefix else ""
    if not _is_allowed(list_prefix, *scopes):
        return json.dumps({"ok": False, "error": "key_not_allowed"})
    limit = max(1, min(int(max_keys or 200), _MAX_LIST_KEYS))
    try:
        async def _call() -> dict:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    client.list_objects_v2,
                    Bucket=bucket, Prefix=list_prefix, MaxKeys=limit,
                ),
                timeout=_OP_TIMEOUT_SECONDS,
            )
        response = await _call()
    except Exception as exc:
        logger.warning("s3_list_objects failed bucket=%s (%s)", bucket, type(exc).__name__)
        _log_op(False, "list", bucket, norm_prefix or "")
        return json.dumps({"ok": False, "error": _s3_error_code(exc)})
    objects = [
        {"key": o["Key"], "size_bytes": o.get("Size", 0), "modified": o.get("LastModified").isoformat() if o.get("LastModified") else None}
        for o in response.get("Contents", [])
        if _is_allowed(_normalise_key(o["Key"]) or "", *scopes)
    ]
    _log_op(True, "list", bucket, list_prefix)
    return json.dumps({
        "ok": True, "bucket": bucket, "prefix": list_prefix,
        "objects": objects, "truncated": bool(response.get("IsTruncated")),
    })


_TEXTUAL_CONTENT_TYPES = ("text/", "application/json", "application/xml", "application/csv",
                          "application/javascript", "application/x-yaml", "image/svg")


async def _get_object(connector_slug: str, key: str, max_chars: int | None, resource_scope: dict | None = None) -> str:
    client, bucket, scopes, error = await _resolve_s3_target(connector_slug, resource_scope)
    if error is not None:
        return json.dumps({"ok": False, "error": error})
    norm_key = _normalise_key(key)
    if norm_key is None or not _is_allowed(norm_key, *scopes):
        return json.dumps({"ok": False, "error": "key_not_allowed"})
    cap = max(1, min(int(max_chars or _MAX_GET_CHARS), _MAX_GET_CHARS))
    try:
        async def _call() -> tuple[bytes, dict]:
            response = await asyncio.wait_for(
                asyncio.to_thread(client.get_object, Bucket=bucket, Key=norm_key),
                timeout=_OP_TIMEOUT_SECONDS,
            )
            # Read one byte past the cap so truncation is detectable without
            # buffering an unbounded body into memory.
            body = await asyncio.to_thread(response["Body"].read, cap + 1)
            return body, response
        raw, response = await _call()
    except Exception as exc:
        logger.warning("s3_get_object failed bucket=%s key=%s (%s)", bucket, norm_key, type(exc).__name__)
        _log_op(False, "get", bucket, norm_key)
        return json.dumps({"ok": False, "error": _s3_error_code(exc)})

    content_type = response.get("ContentType") or ""
    size = response.get("ContentLength", len(raw))
    truncated = len(raw) > cap
    payload: dict[str, Any] = {
        "ok": True, "key": norm_key, "bucket": bucket,
        "content_type": content_type, "size_bytes": size,
    }
    textual = content_type.startswith(_TEXTUAL_CONTENT_TYPES)
    try:
        text = raw.decode("utf-8") if textual else None
    except UnicodeDecodeError:
        text = None
    if text is None:
        payload["binary"] = True
        payload["content"] = None
    else:
        payload["content"] = text[:cap]
        payload["truncated"] = truncated
    _log_op(True, "get", bucket, norm_key)
    return json.dumps(payload)


async def _put_object(connector_slug: str, key: str, content: str, content_type: str | None, resource_scope: dict | None = None) -> str:
    client, bucket, scopes, error = await _resolve_s3_target(connector_slug, resource_scope)
    if error is not None:
        return json.dumps({"ok": False, "error": error})
    norm_key = _normalise_key(key)
    if norm_key is None or not _is_allowed(norm_key, *scopes):
        return json.dumps({"ok": False, "error": "key_not_allowed"})
    if not content:
        return json.dumps({"ok": False, "error": "empty_content"})
    if len(content) > _MAX_PUT_CHARS:
        return json.dumps({"ok": False, "error": "too_large"})
    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.put_object,
                Bucket=bucket, Key=norm_key,
                Body=content.encode("utf-8"),
                ContentType=content_type or "text/plain; charset=utf-8",
            ),
            timeout=_OP_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        logger.warning("s3_put_object failed bucket=%s key=%s (%s)", bucket, norm_key, type(exc).__name__)
        _log_op(False, "put", bucket, norm_key)
        return json.dumps({"ok": False, "error": _s3_error_code(exc)})
    _log_op(True, "put", bucket, norm_key)
    return json.dumps({"ok": True, "key": norm_key, "bucket": bucket, "etag": response.get("ETag")})


def make_s3_tool(
    slug: str, connector_slug: str, description: str, handler_key: str,
    resource_scope: dict | None = None,
) -> StructuredTool:
    """Build a workflow/agent tool step bound to one S3 connector. The
    connector slug and the definition's resource_scope are captured
    server-side here, mirroring how make_snowflake_definition_tools binds
    its connector and table scope."""
    name = slug.replace("-", "_")
    if handler_key == "s3_list_objects":
        async def _run(prefix: str | None = None, max_keys: int | None = None) -> str:
            return await _list_objects(connector_slug, prefix, max_keys, resource_scope)
    elif handler_key == "s3_get_object":
        async def _run(key: str, max_chars: int | None = None) -> str:
            return await _get_object(connector_slug, key, max_chars, resource_scope)
    else:  # s3_put_object
        async def _run(key: str, content: str, content_type: str | None = None) -> str:
            return await _put_object(connector_slug, key, content, content_type, resource_scope)

    return StructuredTool.from_function(
        coroutine=_run,
        name=name,
        description=description or f"S3 {handler_key.removeprefix('s3_')} through connector '{connector_slug}'",
    )
