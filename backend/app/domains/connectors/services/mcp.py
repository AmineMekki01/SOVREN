"""Guarded outbound MCP client over Streamable HTTP.

Speaks to remote MCP servers configured on ``mcp`` connectors. Everything the
server sends back (tool names, descriptions, schemas, results) is treated as
untrusted: catalogs and schemas are bounded and validated before they can be
turned into catalog tools, redirects are rejected outright, and every response
body is capped at ``MAX_RESPONSE_BYTES`` decoded bytes.

Only public HTTPS endpoints on port 443 are supported, either bearer
authenticated or explicitly unauthenticated (``auth_type`` ``none``).
Sockets are pinned to freshly resolved public addresses through
``PublicHTTPSAsyncTransport`` so DNS answers cannot be swapped after
validation.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import mcp.types as types
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.execution_context import current_context
from app.core.public_https import (
    PublicHTTPSAsyncTransport,
    UnsafeEndpointError,
    resolve_public_addresses,
    validate_public_https_url,
)
from app.core.tenant_context import get_current_tenant
from app.domains.connectors.schemas import normalize_mcp_connector_config
from app.domains.connectors.secret_schemas import validate_mcp_credentials
from app.models import Connector

logger = logging.getLogger(__name__)

# Hard bounds for anything the remote server controls.
MAX_TOOL_NAME_LENGTH = 128
MAX_DESCRIPTION_LENGTH = 4000
MAX_SCHEMA_BYTES = 64 * 1024
MAX_SCHEMA_DEPTH = 20
MAX_SCHEMA_NODES = 1000
MAX_ARGS_BYTES = 64 * 1024
MAX_ARGS_DEPTH = 20
MAX_CURSOR_LENGTH = 1024
MAX_PAGES = 10
MAX_TOOLS = 100
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_TOOL_ERROR_TEXT = 4000

CONNECT_TIMEOUT_SECONDS = 5.0
READ_TIMEOUT_SECONDS = 30.0
OPERATION_TIMEOUT_SECONDS = 30.0
DNS_TIMEOUT_SECONDS = 5.0

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

# JSON Schema features a remote server could use to make us fetch, match, or
# evaluate attacker-controlled content. First version rejects them entirely.
_UNSUPPORTED_SCHEMA_KEYWORDS = frozenset({
    "$ref",
    "$dynamicRef",
    "$recursiveRef",
    "pattern",
    "patternProperties",
})
_HEADER_ANNOTATION_RE = re.compile(r"^x-mcp-header", re.IGNORECASE)

# Keywords whose value is itself a subschema (the legacy tuple form of
# ``items`` is a list of subschemas).
_SCHEMA_VALUED_KEYWORDS = frozenset({
    "additionalProperties",
    "unevaluatedProperties",
    "propertyNames",
    "items",
    "contains",
    "unevaluatedItems",
    "not",
    "if",
    "then",
    "else",
})
# Keywords whose value is a list of subschemas.
_SCHEMA_ARRAY_KEYWORDS = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})
# Keywords whose value is a map of names to subschemas: only the values are
# schemas, the keys are argument names and are never interpreted as keywords.
_SCHEMA_MAP_KEYWORDS = frozenset({"properties", "$defs", "definitions", "dependentSchemas"})


class McpCallError(Exception):
    """A safe-to-surface MCP failure with a static error code and detail.

    The detail is always a constant string, never raw server text, so callers
    may return it in API responses or agent-facing envelopes.
    """

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class ResponseTooLargeError(Exception):
    """An MCP response exceeded the decoded byte limit."""


@dataclass
class DiscoveredTool:
    """A tool advertised by a remote MCP server, after local guarding."""

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    read_only_hint: bool
    title: str | None
    supported: bool
    reason: str | None


def _normalized_connector_config(connector: Connector) -> dict[str, Any]:
    """Re-run the full config policy on a stored connector.

    Runtime repeats the write-time policy so a stale or malformed stored row
    cannot weaken it.

    Raises:
        McpCallError: If the config is missing or malformed.
    """
    config = connector.config if isinstance(connector.config, dict) else {}
    try:
        return normalize_mcp_connector_config(config)
    except ValueError as exc:
        raise McpCallError("invalid_endpoint", "The MCP endpoint configuration is invalid.") from exc


def mcp_connector_url(connector: Connector) -> str:
    """Return the validated endpoint URL from a connector's config.

    DNS validation happens in the pinning transport on every request.

    Raises:
        McpCallError: If the config is missing, malformed, or disabled.
    """
    config = connector.config if isinstance(connector.config, dict) else {}
    if config.get("enabled") is False:
        raise McpCallError("disabled", "The MCP connector is disabled.")
    return _normalized_connector_config(connector)["url"]


def mcp_connector_auth_type(connector: Connector) -> str:
    """Return the validated auth mode: ``bearer`` (default) or ``none``.

    Raises:
        McpCallError: If the config is missing or malformed.
    """
    return _normalized_connector_config(connector)["auth_type"]


def mcp_bearer_token(credentials: dict[str, Any]) -> str:
    """Extract and re-validate the bearer token from decrypted credentials."""
    error = validate_mcp_credentials("mcp", credentials)
    if error:
        raise McpCallError("invalid_credentials", "The MCP credential is missing or invalid.")
    return credentials["bearer_token"]


def mcp_connector_enabled(connector: Connector) -> bool:
    config = connector.config if isinstance(connector.config, dict) else {}
    return config.get("enabled", True) is not False


def mcp_connector_credentials(connector: Connector) -> dict[str, Any]:
    """Resolve call credentials for the connector's declared auth mode.

    ``Connector.secret`` is lazy-loaded without a tenant predicate, so the
    tenant and type match is enforced here before decryption rather than
    relying on RLS alone. A public connector (``auth_type`` ``none``) skips
    the secret entirely and returns an empty mapping; a stored link to one is
    rejected as inconsistent. Bearer mode never falls back to anonymous.

    Raises:
        McpCallError: If the binding is inconsistent or, in bearer mode, no
            same-tenant ``mcp`` secret is linked.
    """
    tenant_id = get_current_tenant()
    if tenant_id is None or connector.tenant_id != tenant_id:
        raise McpCallError("invalid_credentials", "The MCP connector is not accessible.")
    if mcp_connector_auth_type(connector) == "none":
        if connector.secret_id is not None:
            raise McpCallError(
                "invalid_credentials", "A public MCP connector must not link a secret."
            )
        return {}
    secret = connector.secret
    if secret is None or secret.tenant_id != tenant_id or secret.secret_type != "mcp":
        raise McpCallError("invalid_credentials", "The MCP connector has no matching secret.")
    from app.domains.connectors.services.credentials import get_connector_credentials

    try:
        return get_connector_credentials(connector)
    except ValueError as exc:
        raise McpCallError("invalid_credentials", "The MCP connector has no usable secret.") from exc


def _log_ids() -> tuple[str, str]:
    """Tenant and run identifiers for safe per-operation log lines."""
    ctx = current_context()
    tenant = get_current_tenant() or (ctx.tenant_id if ctx else None) or ""
    run = (ctx.run_id if ctx else None) or ""
    return str(tenant), str(run)


async def validate_mcp_endpoint_dns(url: str) -> None:
    """Bounded DNS check used at connector create/update for early feedback.

    Runtime calls re-resolve through the pinning transport, so this only
    rejects obviously private endpoints before the connector is stored.

    Raises:
        McpCallError: If the host does not resolve to public addresses.
    """
    host = validate_public_https_url(url)
    try:
        async with asyncio.timeout(DNS_TIMEOUT_SECONDS):
            await resolve_public_addresses(host)
    except UnsafeEndpointError as exc:
        raise McpCallError("invalid_endpoint", "The MCP endpoint does not resolve to a public address.") from exc
    except TimeoutError as exc:
        raise McpCallError("unavailable", "The MCP endpoint could not be resolved in time.") from exc
    except Exception as exc:
        raise McpCallError("unavailable", "The MCP endpoint could not be resolved.") from exc


class _BoundedStream(httpx.AsyncByteStream):
    """Wraps a response stream and aborts once the byte cap is exceeded."""

    def __init__(self, inner: httpx.AsyncByteStream) -> None:
        self._inner = inner
        self._seen = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._inner:
            self._seen += len(chunk)
            if self._seen > MAX_RESPONSE_BYTES:
                raise ResponseTooLargeError("MCP response exceeds the size limit")
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()


class _BoundedResponseTransport(httpx.AsyncBaseTransport):
    """Transport decorator: identity encoding only, no redirects, size cap.

    Redirects are rejected here, before the SDK's own same-origin redirect
    handling can see and follow the ``Location`` header.
    """

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["Accept-Encoding"] = "identity"
        response = await self._inner.handle_async_request(request)
        if response.status_code in _REDIRECT_STATUSES:
            with contextlib.suppress(Exception):
                await response.aclose()
            raise UnsafeEndpointError("Endpoint attempted an HTTP redirect")
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if encoding not in ("identity", ""):
            with contextlib.suppress(Exception):
                await response.aclose()
            raise UnsafeEndpointError("Endpoint sent a compressed response")
        declared = response.headers.get("content-length")
        too_large = False
        if declared is not None:
            try:
                too_large = int(declared) > MAX_RESPONSE_BYTES
            except ValueError:
                too_large = False
        if too_large:
            with contextlib.suppress(Exception):
                await response.aclose()
            raise ResponseTooLargeError("MCP response exceeds the size limit")
        response.stream = _BoundedStream(response.stream)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


def _build_http_client(
    url: str,
    bearer_token: str | None,
    *,
    resolver=None,
    inner_transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Build a pinned client for one MCP endpoint.

    ``bearer_token=None`` sends no Authorization header (public endpoints).
    ``resolver``/``inner_transport`` exist so tests can inject a fake resolver
    and transport without weakening the production SSRF guard.
    """
    host = validate_public_https_url(url)
    # resolver=None must fall back to the real public-address resolver, not
    # override the transport's default callable with None.
    transport = _BoundedResponseTransport(
        PublicHTTPSAsyncTransport(
            host,
            resolver=resolver if resolver is not None else resolve_public_addresses,
            transport=inner_transport,
        )
    )
    headers = {"Authorization": f"Bearer {bearer_token}"} if bearer_token is not None else {}
    return httpx.AsyncClient(
        transport=transport,
        headers=headers,
        timeout=httpx.Timeout(READ_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
        trust_env=False,
        follow_redirects=False,
    )


@contextlib.asynccontextmanager
async def _mcp_session(
    connector: Connector,
    credentials: dict[str, Any],
    *,
    resolver=None,
    inner_transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[ClientSession]:
    """Open an initialized MCP client session with default (deny-all) callbacks."""
    url = mcp_connector_url(connector)
    token = (
        mcp_bearer_token(credentials)
        if mcp_connector_auth_type(connector) == "bearer"
        else None
    )
    client = _build_http_client(url, token, resolver=resolver, inner_transport=inner_transport)
    async with client:
        async with streamable_http_client(url, http_client=client) as (read_stream, write_stream, _get_sid):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


def _measure_schema(node: Any) -> tuple[int, int]:
    """Return (max depth, node count) of a JSON value, iteratively."""
    max_depth = 0
    nodes = 0
    stack = [(node, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        if nodes > MAX_SCHEMA_NODES:
            return MAX_SCHEMA_DEPTH + 1, nodes
        if depth > max_depth:
            max_depth = depth
            if max_depth > MAX_SCHEMA_DEPTH:
                return max_depth, nodes
        if isinstance(current, dict):
            stack.extend((v, depth + 1) for v in current.values())
        elif isinstance(current, list):
            stack.extend((v, depth + 1) for v in current)
    return max_depth, nodes


def _find_unsupported_keyword(schema: Any) -> str | None:
    """Return the first rejected keyword at a real schema position, or None.

    Only subschema positions are walked. Keys inside ``properties``-style
    maps are argument names, and ``default``/``const``/``enum``/``examples``
    values are literal data, so a parameter literally named ``pattern`` or
    ``$ref`` does not trip the guard.
    """
    stack = [schema]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        for key, value in node.items():
            if key in _UNSUPPORTED_SCHEMA_KEYWORDS or _HEADER_ANNOTATION_RE.match(str(key)):
                return str(key)
            if key in _SCHEMA_VALUED_KEYWORDS:
                if isinstance(value, list):
                    stack.extend(value)
                else:
                    stack.append(value)
            elif key in _SCHEMA_ARRAY_KEYWORDS:
                if isinstance(value, list):
                    stack.extend(value)
            elif key in _SCHEMA_MAP_KEYWORDS:
                if isinstance(value, dict):
                    stack.extend(value.values())
            elif key == "dependencies":
                if isinstance(value, dict):
                    stack.extend(v for v in value.values() if isinstance(v, dict))
    return None


def guard_remote_schema(schema: Any, *, kind: str = "input") -> str | None:
    """Check a remote tool schema against the supported subset.

    Returns a static reason string when the schema is unusable, else None.
    The accepted subset is a bounded, object-shaped, reference-free,
    regex-free Draft 2020-12 schema.
    """
    if not isinstance(schema, dict):
        return "schema is not an object"
    depth, nodes = _measure_schema(schema)
    if depth > MAX_SCHEMA_DEPTH or nodes > MAX_SCHEMA_NODES:
        return "schema exceeds the complexity limit"
    try:
        serialized = json.dumps(schema, default=None, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return "schema is not JSON-serializable"
    if len(serialized.encode("utf-8")) > MAX_SCHEMA_BYTES:
        return "schema exceeds the size limit"
    unsupported = _find_unsupported_keyword(schema)
    if unsupported:
        return f"unsupported schema keyword: {unsupported}"
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        return "schema is not valid JSON Schema"
    except Exception:
        return "schema could not be validated"
    if schema.get("type") != "object":
        return f"{kind} schema must be an object schema"
    properties = schema.get("properties")
    if properties is not None and not isinstance(properties, dict):
        return f"{kind} schema properties must be an object"
    return None


def guard_tool_name(name: Any) -> str | None:
    """Return a static reason when a remote tool name is unusable, else None."""
    if not isinstance(name, str) or not name:
        return "tool name is missing"
    if len(name) > MAX_TOOL_NAME_LENGTH:
        return "tool name exceeds the length limit"
    return None


def tool_schema_hash(input_schema: dict[str, Any], output_schema: dict[str, Any] | None) -> str:
    """Canonical hash over the imported input and output schemas.

    Any drift between the imported snapshot and the server's current schema
    changes the hash, so the runtime can refuse to call before invoking.
    """
    canonical = json.dumps(
        {"input": input_schema, "output": output_schema},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_tool_arguments(schema: dict[str, Any], arguments: Any) -> str | None:
    """Validate call arguments against the captured input schema.

    Unknown top-level keys are rejected whenever the schema declares
    properties, even if the schema's ``additionalProperties`` allows them:
    the imported contract is the declared property set.

    Returns a static reason when invalid, else None.
    """
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    stack = [(arguments, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_ARGS_DEPTH:
            return "arguments exceed the depth limit"
        if isinstance(node, dict):
            stack.extend((v, depth + 1) for v in node.values())
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)
    try:
        serialized = json.dumps(arguments, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return "arguments are not JSON-serializable"
    if len(serialized.encode("utf-8")) > MAX_ARGS_BYTES:
        return "arguments exceed the size limit"
    properties = schema.get("properties")
    if isinstance(properties, dict):
        unknown = set(arguments) - set(properties)
        if unknown:
            return "arguments contain undeclared keys"
    try:
        Draft202012Validator(schema).validate(arguments)
    except ValidationError:
        return "arguments fail schema validation"
    except SchemaError:
        return "tool input schema is invalid"
    except Exception:
        return "arguments could not be validated"
    return None


async def _list_all_tools(session: ClientSession) -> list[types.Tool]:
    """Fetch the full remote catalog with strict pagination bounds."""
    tools: list[types.Tool] = []
    seen_names: set[str] = set()
    seen_cursors: set[str] = set()
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        result = await session.list_tools(cursor=cursor)
        for tool in result.tools:
            if tool.name in seen_names:
                raise McpCallError("unavailable", "The remote catalog contains duplicate tool names.")
            seen_names.add(tool.name)
            tools.append(tool)
        if len(tools) > MAX_TOOLS:
            raise McpCallError("unavailable", "The remote catalog exceeds the tool limit.")
        cursor = result.nextCursor
        if cursor is None:
            return tools
        if not isinstance(cursor, str) or not cursor or len(cursor) > MAX_CURSOR_LENGTH:
            raise McpCallError("unavailable", "The remote server returned an invalid cursor.")
        if cursor in seen_cursors:
            raise McpCallError("unavailable", "The remote server repeated a pagination cursor.")
        seen_cursors.add(cursor)
    raise McpCallError("unavailable", "The remote catalog exceeds the pagination limit.")


def _discoverable(tool: types.Tool) -> DiscoveredTool:
    """Convert an SDK Tool into a guarded catalog entry."""
    name_error = guard_tool_name(tool.name)
    input_reason = name_error or guard_remote_schema(tool.inputSchema, kind="input")
    output_schema = tool.outputSchema if isinstance(tool.outputSchema, dict) else None
    output_reason = (
        guard_remote_schema(tool.outputSchema, kind="output")
        if input_reason is None and tool.outputSchema is not None
        else None
    )
    reason = input_reason or output_reason
    annotations = tool.annotations
    title = None
    if annotations is not None and isinstance(annotations.title, str) and annotations.title.strip():
        title = annotations.title.strip()[:MAX_TOOL_NAME_LENGTH]
    description = ""
    if isinstance(tool.description, str):
        description = tool.description.strip()[:MAX_DESCRIPTION_LENGTH]
    return DiscoveredTool(
        name=tool.name,
        description=description,
        input_schema=tool.inputSchema if isinstance(tool.inputSchema, dict) else {},
        output_schema=output_schema,
        read_only_hint=bool(annotations and getattr(annotations, "readOnlyHint", False)),
        title=title,
        supported=reason is None,
        reason=reason,
    )


def _leaf_exceptions(exc: BaseException) -> list[BaseException]:
    """Flatten nested exception groups into their leaf exceptions.

    The SDK runs requests and cleanup in a task group, so a single failure can
    surface as a group with several leaves; the most specific leaf wins rather
    than whichever happened to be first.
    """
    if isinstance(exc, BaseExceptionGroup):
        leaves: list[BaseException] = []
        for sub in exc.exceptions:
            leaves.extend(_leaf_exceptions(sub))
        return leaves or [exc]
    return [exc]


def _map_exception(exc: BaseException) -> McpCallError:
    """Map an arbitrary failure to a safe static error."""
    leaves = _leaf_exceptions(exc)
    for leaf in leaves:
        if isinstance(leaf, McpCallError):
            return leaf
    for leaf in leaves:
        if isinstance(leaf, ResponseTooLargeError):
            return McpCallError("payload_too_large", "The MCP response exceeds the size limit.")
    for leaf in leaves:
        if isinstance(leaf, UnsafeEndpointError):
            return McpCallError("invalid_endpoint", "The MCP endpoint failed the egress policy.")
    for leaf in leaves:
        if isinstance(leaf, httpx.HTTPStatusError):
            if leaf.response.status_code in (401, 403):
                return McpCallError("auth", "The MCP server rejected the credentials.")
            return McpCallError("unavailable", "The MCP server returned an error.")
    for leaf in leaves:
        if isinstance(leaf, (TimeoutError, httpx.TimeoutException)):
            return McpCallError("timeout", "The MCP request timed out.")
    for leaf in leaves:
        if isinstance(leaf, (httpx.ConnectError, httpx.NetworkError)):
            return McpCallError("unavailable", "The MCP server is unreachable.")
    return McpCallError("unavailable", "The MCP request failed.")


def _result_envelope(result: types.CallToolResult) -> dict[str, Any]:
    """Convert a CallToolResult into a stable, text-only JSON envelope."""
    if result.isError:
        texts: list[dict[str, Any]] = []
        budget = MAX_TOOL_ERROR_TEXT
        for block in result.content:
            if not isinstance(block, types.TextContent) or budget <= 0:
                continue
            piece = block.text[:budget]
            texts.append({"type": "text", "text": piece})
            budget -= len(piece)
        return {
            "ok": False,
            "error": "tool_error",
            "detail": "The remote tool reported an error.",
            "content": texts,
        }
    content: list[dict[str, Any]] = []
    omitted: set[str] = set()
    for block in result.content:
        if isinstance(block, types.TextContent):
            content.append({"type": "text", "text": block.text})
        else:
            omitted.add(getattr(block, "type", "unknown"))
    envelope: dict[str, Any] = {"ok": True, "content": content}
    if result.structuredContent is not None:
        envelope["structured_content"] = result.structuredContent
    if omitted:
        envelope["omitted_content"] = sorted(omitted)
    return envelope


async def discover_tools(
    connector: Connector,
    credentials: dict[str, Any],
    *,
    resolver=None,
    inner_transport: httpx.AsyncBaseTransport | None = None,
) -> list[DiscoveredTool]:
    """Initialize a session and fetch the remote tool catalog.

    Returns every advertised tool; unusable tools come back with
    ``supported=False`` and a static reason instead of being hidden.

    Raises:
        McpCallError: If the endpoint is invalid, unreachable, or violates
            protocol/catalog bounds.
    """
    started = time.monotonic()
    status = "ok"
    try:
        async with asyncio.timeout(OPERATION_TIMEOUT_SECONDS):
            async with _mcp_session(
                connector, credentials, resolver=resolver, inner_transport=inner_transport
            ) as session:
                tools = await _list_all_tools(session)
                return [_discoverable(t) for t in tools]
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except Exception as exc:
        # An ExceptionGroup leaf can still be a cancellation: propagate it
        # rather than reporting the call as a plain failure.
        if any(isinstance(leaf, asyncio.CancelledError) for leaf in _leaf_exceptions(exc)):
            status = "cancelled"
            raise
        status = "error"
        raise _map_exception(exc) from exc
    finally:
        tenant, run = _log_ids()
        logger.info(
            "mcp_discover connector=%s tenant=%s run=%s status=%s duration_ms=%d",
            connector.slug,
            tenant,
            run,
            status,
            int((time.monotonic() - started) * 1000),
        )


async def call_remote_tool(
    connector: Connector,
    credentials: dict[str, Any],
    *,
    remote_name: str,
    expected_schema_hash: str,
    arguments: dict[str, Any],
    resolver=None,
    inner_transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Call one bound remote tool and return a stable JSON envelope.

    Inside one session, the remote catalog is re-fetched and the exact
    imported schema hash is confirmed before the call is made. The envelope
    is ``{"ok": True, ...}`` on success and ``{"ok": False, "error": code,
    "detail": static}`` on any failure, including remote ``isError``
    results.
    """
    started = time.monotonic()
    status = "ok"
    try:
        async with asyncio.timeout(OPERATION_TIMEOUT_SECONDS):
            async with _mcp_session(
                connector, credentials, resolver=resolver, inner_transport=inner_transport
            ) as session:
                tools = await _list_all_tools(session)
                remote = next((t for t in tools if t.name == remote_name), None)
                if remote is None:
                    raise McpCallError(
                        "tool_definition_changed",
                        "The remote tool is no longer available.",
                    )
                discovered = _discoverable(remote)
                if not discovered.supported:
                    raise McpCallError("invalid_schema", "The remote tool schema is unsupported.")
                if tool_schema_hash(discovered.input_schema, discovered.output_schema) != expected_schema_hash:
                    raise McpCallError(
                        "tool_definition_changed",
                        "The remote tool schema changed since import.",
                    )
                arg_error = validate_tool_arguments(discovered.input_schema, arguments)
                if arg_error:
                    raise McpCallError("invalid_arguments", "The arguments do not match the tool schema.")
                result = await session.call_tool(remote_name, arguments)
                return _result_envelope(result)
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except Exception as exc:
        if any(isinstance(leaf, asyncio.CancelledError) for leaf in _leaf_exceptions(exc)):
            status = "cancelled"
            raise
        status = "error"
        raise _map_exception(exc) from exc
    finally:
        tenant, run = _log_ids()
        logger.info(
            "mcp_call connector=%s tool=%s tenant=%s run=%s status=%s duration_ms=%d",
            connector.slug,
            remote_name,
            tenant,
            run,
            status,
            int((time.monotonic() - started) * 1000),
        )


def mcp_error_envelope(exc: BaseException) -> dict[str, Any]:
    """Build the ``ok: False`` envelope for a failed call."""
    if isinstance(exc, McpCallError):
        return {"ok": False, "error": exc.code, "detail": exc.detail}
    mapped = _map_exception(exc)
    return {"ok": False, "error": mapped.code, "detail": mapped.detail}
