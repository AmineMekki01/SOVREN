"""Tests for the guarded outbound MCP client (app.domains.connectors.services.mcp).

A fake MCP server runs inside httpx.MockTransport; the real SDK client and
the real pinning transport stay in the loop, with only DNS and the socket
replaced.
"""

import asyncio
import gzip
import ipaddress
import json
import uuid

import httpx
import pytest
from mcp.types import LATEST_PROTOCOL_VERSION

from app.domains.connectors.services import mcp as mcp_service
from app.domains.connectors.services.mcp import McpCallError
from app.domains.connectors.schemas import normalize_mcp_connector_config
from app.models import Connector

ENDPOINT = "https://mcp.example.com/mcp"


async def _public_resolver(hostname: str, port: int = 443):
    return (ipaddress.ip_address("93.184.216.34"),)


def _connector(**config_overrides) -> Connector:
    config = {"url": ENDPOINT, "enabled": True}
    config.update(config_overrides)
    return Connector(
        slug="acme-mcp",
        name="Acme MCP",
        connector_type="mcp",
        tenant_id=uuid.uuid4(),
        config=config,
    )


def _credentials():
    return {"bearer_token": "tok-test"}


def _tool(name, schema=None, **extra):
    tool = {
        "name": name,
        "description": f"Tool {name}",
        "inputSchema": schema or {"type": "object", "properties": {"q": {"type": "string"}}},
    }
    tool.update(extra)
    return tool


def _jsonrpc(request, result, session_id=None):
    body = json.loads(request.content)
    headers = {"content-type": "application/json"}
    if session_id:
        headers["mcp-session-id"] = session_id
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, headers=headers)


def _sse_result(request, result):
    body = json.loads(request.content)
    payload = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result})
    data = f"event: message\ndata: {payload}\n\n".encode()
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=data)


def make_server(*, tools=None, call_result=None, call_sse=False, pages=None, session_id="sess-1"):
    """Build a fake MCP server. ``pages`` is a list of tools/list result dicts
    consumed in order when set; otherwise ``tools`` is returned in one page."""
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(405)
        if request.method == "DELETE":
            return httpx.Response(200)
        payload = json.loads(request.content)
        method = payload.get("method")
        if method == "initialize":
            return _jsonrpc(
                request,
                {
                    "protocolVersion": LATEST_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fake", "version": "0"},
                },
                session_id,
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            page = pages.pop(0) if pages else {"tools": tools or [], "nextCursor": None}
            return _jsonrpc(request, page)
        if method == "tools/call":
            if call_sse:
                return _sse_result(request, call_result)
            return _jsonrpc(request, call_result)
        return httpx.Response(400)

    return handler, requests


def _call_envelope(text="hello", structured=None, is_error=False):
    result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if structured is not None:
        result["structuredContent"] = structured
    return result


async def _discover(connector, handler, **kwargs):
    return await mcp_service.discover_tools(
        connector,
        _credentials(),
        resolver=_public_resolver,
        inner_transport=httpx.MockTransport(handler),
        **kwargs,
    )


async def _call(connector, handler, *, remote_name="get_user", schema=None, hash_=None, arguments=None):
    schema = schema or {"type": "object", "properties": {"q": {"type": "string"}}}
    expected = hash_ or mcp_service.tool_schema_hash(schema, None)
    return await mcp_service.call_remote_tool(
        connector,
        _credentials(),
        remote_name=remote_name,
        expected_schema_hash=expected,
        arguments=arguments if arguments is not None else {"q": "x"},
        resolver=_public_resolver,
        inner_transport=httpx.MockTransport(handler),
    )


async def test_discover_lists_tools_and_terminates_session():
    handler, requests = make_server(tools=[_tool("get_user"), _tool("list_orders")])
    tools = await _discover(_connector(), handler)

    assert [t.name for t in tools] == ["get_user", "list_orders"]
    assert all(t.supported for t in tools)

    methods = [json.loads(r.content).get("method") for r in requests if r.method == "POST"]
    assert methods[0] == "initialize"
    assert "notifications/initialized" in methods
    assert "tools/list" in methods
    # The bearer token reaches the server on every request.
    assert all(r.headers.get("authorization") == "Bearer tok-test" for r in requests)
    # Session termination was sent on close.
    assert any(r.method == "DELETE" and r.headers.get("mcp-session-id") == "sess-1" for r in requests)


async def test_public_mode_sends_no_authorization_on_discovery_and_call():
    """``auth_type`` ``none`` takes empty credentials and never adds an
    Authorization header to any request, including session teardown."""
    connector = _connector(auth_type="none")
    schema = {"type": "object", "properties": {"q": {"type": "string"}}}
    handler, requests = make_server(
        tools=[_tool("get_user", schema=schema)],
        call_result=_call_envelope("hi"),
    )
    inner = httpx.MockTransport(handler)

    tools = await mcp_service.discover_tools(
        connector, {}, resolver=_public_resolver, inner_transport=inner
    )
    assert [t.name for t in tools] == ["get_user"]

    result = await mcp_service.call_remote_tool(
        connector,
        {},
        remote_name="get_user",
        expected_schema_hash=mcp_service.tool_schema_hash(schema, None),
        arguments={"q": "x"},
        resolver=_public_resolver,
        inner_transport=inner,
    )
    assert result["ok"] is True
    assert requests
    assert all("authorization" not in r.headers for r in requests)


async def test_omitted_auth_type_defaults_to_bearer_header():
    """Configs written before auth modes existed keep sending the bearer
    token exactly as before."""
    handler, requests = make_server(tools=[_tool("get_user")])
    await _discover(_connector(), handler)
    assert all(r.headers.get("authorization") == "Bearer tok-test" for r in requests)


async def test_public_mode_ignores_supplied_credentials_header():
    """Even if a caller passes credentials to a public connector, no
    Authorization header is ever built from them."""
    handler, requests = make_server(tools=[_tool("get_user")])
    tools = await mcp_service.discover_tools(
        _connector(auth_type="none"),
        {"bearer_token": "tok-test"},
        resolver=_public_resolver,
        inner_transport=httpx.MockTransport(handler),
    )
    assert [t.name for t in tools] == ["get_user"]
    assert all("authorization" not in r.headers for r in requests)


async def test_discover_paginates_within_limits():
    handler, _ = make_server(pages=[
        {"tools": [_tool("t1")], "nextCursor": "c1"},
        {"tools": [_tool("t2")], "nextCursor": None},
    ])
    tools = await _discover(_connector(), handler)
    assert [t.name for t in tools] == ["t1", "t2"]


async def test_discover_rejects_repeated_cursor():
    handler, _ = make_server(pages=[
        {"tools": [_tool("t1")], "nextCursor": "c1"},
        {"tools": [_tool("t2")], "nextCursor": "c1"},
        {"tools": [_tool("t3")], "nextCursor": None},
    ])
    with pytest.raises(McpCallError, match="cursor"):
        await _discover(_connector(), handler)


async def test_discover_rejects_duplicate_names():
    handler, _ = make_server(tools=[_tool("dup"), _tool("dup")])
    with pytest.raises(McpCallError, match="duplicate"):
        await _discover(_connector(), handler)


async def test_discover_marks_unsupported_tools():
    tools_list = [
        _tool("good"),
        _tool("has_ref", schema={"type": "object", "properties": {"x": {"$ref": "#/definitions/x"}}, "definitions": {"x": {"type": "string"}}}),
        _tool("has_pattern", schema={"type": "object", "properties": {"x": {"type": "string", "pattern": "^a"}}}),
        _tool("not_object", schema={"type": "array", "items": {}}),
        _tool("bad_out", outputSchema={"type": "object", "properties": {"r": {"$ref": "#/definitions/x"}}}),
        _tool("x" * 200),
    ]
    handler, _ = make_server(tools=tools_list)
    tools = await _discover(_connector(), handler)
    by_name = {t.name: t for t in tools}
    assert by_name["good"].supported
    assert not by_name["has_ref"].supported and "$ref" in by_name["has_ref"].reason
    assert not by_name["has_pattern"].supported and "pattern" in by_name["has_pattern"].reason
    assert not by_name["not_object"].supported
    assert not by_name["bad_out"].supported and "$ref" in by_name["bad_out"].reason
    assert not by_name["x" * 200].supported


async def test_parameters_named_like_schema_keywords_are_supported():
    """Property names inside ``properties`` maps are argument names, not
    keywords: a search tool with a ``pattern`` parameter (or even ``$ref``)
    must be importable, and literal defaults are never scanned."""
    schema = {
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "default": {"pattern": "value", "$ref": "literal"},
            },
            "$ref": {"type": "string"},
        },
        "required": ["pattern"],
    }
    handler, _ = make_server(tools=[_tool("search", schema=schema)])
    tools = await _discover(_connector(), handler)
    assert tools[0].supported is True
    assert tools[0].reason is None


async def test_call_validates_arguments_named_like_schema_keywords():
    """Arguments named ``pattern`` validate like any declared property."""
    schema = {
        "type": "object",
        "properties": {"pattern": {"type": "string"}},
        "required": ["pattern"],
        "additionalProperties": False,
    }
    handler, _ = make_server(
        tools=[_tool("search", schema=schema)],
        call_result=_call_envelope("found"),
    )
    result = await _call(
        _connector(), handler,
        remote_name="search", schema=schema, arguments={"pattern": "a+b"},
    )
    assert result["ok"] is True
    assert result["content"][0]["text"] == "found"


def test_guard_rejects_keywords_only_in_schema_positions():
    """The banned keywords still reject when they appear as actual schema
    keywords at nested positions."""
    assert "pattern" in mcp_service.guard_remote_schema(
        {"type": "object", "properties": {"q": {"type": "string", "pattern": "^a"}}}
    )
    assert "$ref" in mcp_service.guard_remote_schema(
        {"type": "object",
         "properties": {"q": {"type": "array", "items": {"$ref": "#/definitions/x"}}}}
    )
    assert "x-mcp-header" in mcp_service.guard_remote_schema(
        {"type": "object",
         "properties": {"q": {"type": "string", "x-mcp-header": "Authorization"}}}
    )


async def test_call_returns_text_and_structured_content():
    schema = {"type": "object", "properties": {"q": {"type": "string"}}, "additionalProperties": False}
    handler, requests = make_server(
        tools=[_tool("get_user", schema=schema, outputSchema={"type": "object", "properties": {"name": {"type": "string"}}})],
        call_result=_call_envelope("hi", structured={"name": "Ada"}),
    )
    connector = _connector()
    expected = mcp_service.tool_schema_hash(schema, {"type": "object", "properties": {"name": {"type": "string"}}})
    result = await _call(connector, handler, schema=schema, hash_=expected, arguments={"q": "ada"})

    assert result["ok"] is True
    assert result["content"] == [{"type": "text", "text": "hi"}]
    assert result["structured_content"] == {"name": "Ada"}
    calls = [r for r in requests if r.method == "POST" and json.loads(r.content).get("method") == "tools/call"]
    assert len(calls) == 1
    params = json.loads(calls[0].content)["params"]
    assert params["name"] == "get_user"
    assert params["arguments"] == {"q": "ada"}


async def test_call_accepts_sse_framed_result():
    handler, _ = make_server(
        tools=[_tool("get_user")],
        call_result=_call_envelope("via sse"),
        call_sse=True,
    )
    result = await _call(_connector(), handler)
    assert result["ok"] is True
    assert result["content"] == [{"type": "text", "text": "via sse"}]


async def test_call_maps_iserror_to_ok_false():
    handler, _ = make_server(tools=[_tool("get_user")], call_result=_call_envelope("server exploded", is_error=True))
    result = await _call(_connector(), handler)
    assert result["ok"] is False
    assert result["error"] == "tool_error"
    assert result["content"][0]["text"] == "server exploded"


async def test_call_omits_binary_blocks():
    result_payload = {
        "content": [
            {"type": "text", "text": "done"},
            {"type": "image", "data": "AAAA", "mimeType": "image/png"},
        ],
        "isError": False,
    }
    handler, _ = make_server(tools=[_tool("get_user")], call_result=result_payload)
    result = await _call(_connector(), handler)
    assert result["ok"] is True
    assert result["content"] == [{"type": "text", "text": "done"}]
    assert result["omitted_content"] == ["image"]


async def test_call_refuses_schema_drift():
    handler, requests = make_server(tools=[_tool("get_user")])
    result_error = None
    try:
        await _call(_connector(), handler, hash_="0" * 64)
    except McpCallError as exc:
        result_error = exc
    assert result_error is not None and result_error.code == "tool_definition_changed"
    assert not any(
        r.method == "POST" and json.loads(r.content).get("method") == "tools/call" for r in requests
    )


async def test_call_refuses_missing_remote_tool():
    handler, _ = make_server(tools=[_tool("other_tool")])
    with pytest.raises(McpCallError, match="tool_definition_changed"):
        await _call(_connector(), handler)


async def test_call_refuses_invalid_arguments_before_remote_call():
    handler, requests = make_server(tools=[_tool("get_user")])
    with pytest.raises(McpCallError, match="invalid_arguments"):
        await _call(_connector(), handler, arguments={"unknown_field": 1})
    assert not any(
        r.method == "POST" and json.loads(r.content).get("method") == "tools/call" for r in requests
    )


async def test_call_refuses_wrong_argument_types():
    handler, _ = make_server(tools=[_tool("get_user")])
    with pytest.raises(McpCallError, match="invalid_arguments"):
        await _call(_connector(), handler, arguments={"q": 123})


async def test_call_maps_401_to_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "nope"})

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), handler)
    assert exc_info.value.code == "auth"
    assert "tok-test" not in str(exc_info.value)


async def test_call_maps_403_to_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403)

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), handler)
    assert exc_info.value.code == "auth"


async def test_redirects_are_rejected_even_same_origin():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/other"})

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), handler)
    assert exc_info.value.code == "invalid_endpoint"


async def test_oversized_response_is_rejected():
    big = "x" * (mcp_service.MAX_RESPONSE_BYTES + 10)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/json"}, content=big.encode())

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), handler)
    assert exc_info.value.code == "payload_too_large"


async def test_compressed_response_is_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-encoding": "gzip"}, content=gzip.compress(b"xx")
        )

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), handler)
    assert exc_info.value.code == "invalid_endpoint"


async def test_operation_timeout_maps_to_timeout(monkeypatch):
    monkeypatch.setattr(mcp_service, "OPERATION_TIMEOUT_SECONDS", 0.1)

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return httpx.Response(200)

    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(), slow_handler)
    assert exc_info.value.code == "timeout"


async def test_disabled_connector_fails_without_network():
    handler, requests = make_server()
    with pytest.raises(McpCallError) as exc_info:
        await _discover(_connector(enabled=False), handler)
    assert exc_info.value.code == "disabled"
    assert requests == []


async def test_missing_bearer_fails_before_network():
    handler, requests = make_server()
    with pytest.raises(McpCallError) as exc_info:
        await mcp_service.discover_tools(
            _connector(),
            {},
            resolver=_public_resolver,
            inner_transport=httpx.MockTransport(handler),
        )
    assert exc_info.value.code == "invalid_credentials"
    assert requests == []


@pytest.mark.parametrize("url", [
    "http://mcp.example.com/mcp",
    "https://127.0.0.1/mcp",
    "https://localhost/mcp",
    "https://mcp.example.com:8443/mcp",
    "https://user:pw@mcp.example.com/mcp",
    "https://mcp.example.com/mcp?x=1",
    "https://mcp.example.com/mcp#frag",
    "",
    "notaurl",
])
def test_config_rejects_bad_urls(url):
    with pytest.raises(ValueError):
        normalize_mcp_connector_config({"url": url})


def test_config_rejects_extra_keys_and_non_bool_enabled():
    with pytest.raises(ValueError):
        normalize_mcp_connector_config({"url": ENDPOINT, "api_key": "smuggled"})
    with pytest.raises(ValueError):
        normalize_mcp_connector_config({"url": ENDPOINT, "enabled": "yes"})
    with pytest.raises(ValueError):
        normalize_mcp_connector_config(None)


def test_config_normalizes_defaults():
    assert normalize_mcp_connector_config({"url": ENDPOINT}) == {
        "url": ENDPOINT, "enabled": True, "auth_type": "bearer",
    }
    assert normalize_mcp_connector_config({"url": ENDPOINT, "enabled": False}) == {
        "url": ENDPOINT, "enabled": False, "auth_type": "bearer",
    }
    assert normalize_mcp_connector_config({"url": ENDPOINT, "auth_type": "none"}) == {
        "url": ENDPOINT, "enabled": True, "auth_type": "none",
    }
    assert normalize_mcp_connector_config({"url": ENDPOINT, "auth_type": "bearer"}) == {
        "url": ENDPOINT, "enabled": True, "auth_type": "bearer",
    }


@pytest.mark.parametrize("auth_type", ["basic", "NONE", "None", "", "oauth2", 0, 1, True, None, ["none"]])
def test_config_rejects_invalid_auth_type(auth_type):
    with pytest.raises(ValueError):
        normalize_mcp_connector_config({"url": ENDPOINT, "auth_type": auth_type})


async def test_dns_check_rejects_private_resolution():
    # localhost resolves to loopback through the real resolver, which fails
    # the public-address check inside resolve_public_addresses.
    with pytest.raises(McpCallError) as exc_info:
        await mcp_service.validate_mcp_endpoint_dns("https://localhost/mcp")
    assert exc_info.value.code == "invalid_endpoint"


async def test_default_resolver_path_uses_module_resolver(monkeypatch):
    """Production calls pass no resolver: the module-level public-address
    resolver must be used, so patching it (not the transport default) proves
    the un-mocked code path actually resolves."""
    monkeypatch.setattr(mcp_service, "resolve_public_addresses", _public_resolver)
    handler, requests = make_server(tools=[_tool("get_user")])
    tools = await mcp_service.discover_tools(
        _connector(),
        _credentials(),
        inner_transport=httpx.MockTransport(handler),
    )
    assert [t.name for t in tools] == ["get_user"]
    assert requests


@pytest.mark.parametrize("config", [
    {"url": ENDPOINT + "?x=1"},
    {"url": ENDPOINT + "#frag"},
    {"url": ENDPOINT, "extra_key": "smuggle"},
    {"url": ENDPOINT, "enabled": "yes"},
    {"url": "https://127.0.0.1/mcp"},
    {"url": "https://localhost/mcp"},
    {"url": ENDPOINT, "auth_type": "bogus"},
    {"url": ENDPOINT, "auth_type": 3},
    {},
    None,
])
async def test_call_rejects_malformed_stored_config_without_network(config):
    """A stale or tampered config row must hit the full config policy at
    runtime, before any socket opens."""
    handler, requests = make_server()
    connector = _connector()
    connector.config = config
    with pytest.raises(McpCallError) as exc_info:
        await mcp_service.call_remote_tool(
            connector,
            _credentials(),
            remote_name="get_user",
            expected_schema_hash="0" * 64,
            arguments={},
            resolver=_public_resolver,
            inner_transport=httpx.MockTransport(handler),
        )
    assert exc_info.value.code == "invalid_endpoint"
    assert requests == []


def test_arguments_reject_non_json_numbers():
    schema = {"type": "object", "properties": {"q": {"type": "number"}}}
    assert mcp_service.validate_tool_arguments(schema, {"q": float("nan")}) is not None
    assert mcp_service.validate_tool_arguments(schema, {"q": float("inf")}) is not None


class _Hang(httpx.AsyncByteStream):
    async def __aiter__(self):
        await asyncio.Event().wait()
        yield b""  # pragma: no cover

    async def aclose(self) -> None:
        pass


def _hanging_call_server():
    """A server that answers everything except tools/call, which hangs."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.method == "GET":
            return httpx.Response(405)
        if request.method == "DELETE":
            return httpx.Response(200)
        payload = json.loads(request.content)
        method = payload.get("method")
        if method == "initialize":
            return _jsonrpc(
                request,
                {"protocolVersion": LATEST_PROTOCOL_VERSION, "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}},
                "sess-1",
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            return _jsonrpc(request, {"tools": [_tool("get_user")], "nextCursor": None})
        if method == "tools/call":
            attempts += 1
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Hang())
        return httpx.Response(400)

    return handler, lambda: attempts


async def test_cancelled_call_is_not_replayed():
    handler, attempts = _hanging_call_server()
    connector = _connector()
    task = asyncio.create_task(_call(connector, handler))
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert attempts() == 1


async def test_call_timeout_maps_to_timeout_without_replay(monkeypatch):
    monkeypatch.setattr(mcp_service, "OPERATION_TIMEOUT_SECONDS", 0.3)
    handler, attempts = _hanging_call_server()
    with pytest.raises(McpCallError) as exc_info:
        await _call(_connector(), handler)
    assert exc_info.value.code == "timeout"
    assert attempts() == 1


async def test_mcp_payloads_never_reach_app_logs(caplog):
    """The SDK logs raw JSON-RPC payloads; configure_logging must silence it."""
    import logging

    from app.core.logging import configure_logging

    configure_logging()
    caplog.clear()
    sdk_logger = logging.getLogger("mcp.client.streamable_http")
    assert sdk_logger.getEffectiveLevel() == logging.CRITICAL
    marker = "SECRET-TOOL-PAYLOAD-1234"
    sdk_logger.debug("Sending message %s", marker)
    sdk_logger.error("Failed with payload %s", marker)
    assert not any(marker in r.getMessage() for r in caplog.records)
