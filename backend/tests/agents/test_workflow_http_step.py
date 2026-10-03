import ipaddress
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest


def test_workflow_url_rejects_uncredentialed_http():
    from app.core.public_https import UnsafeEndpointError, validate_public_https_url

    with pytest.raises(UnsafeEndpointError, match="HTTPS"):
        validate_public_https_url("http://api.example.com/orders")


def test_workflow_url_rejects_credentialed_http():
    from app.core.public_https import UnsafeEndpointError, validate_public_https_url

    with pytest.raises(UnsafeEndpointError, match="HTTPS"):
        validate_public_https_url("http://user:pass@api.example.com/orders")


def test_workflow_url_rejects_https_userinfo():
    from app.core.public_https import UnsafeEndpointError, validate_public_https_url

    with pytest.raises(UnsafeEndpointError, match="credentials"):
        validate_public_https_url("https://user:pass@api.example.com/orders")


def test_workflow_url_allows_public_https_and_exact_allowed_host():
    from app.core.public_https import validate_public_https_url

    assert validate_public_https_url(
        "https://API.example.com/orders", allowed_hosts=["api.example.com"]
    ) == "api.example.com"


@pytest.mark.asyncio
@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"],
    ["169.254.169.254"],
    ["93.184.216.34", "10.0.0.8"],
])
async def test_shared_pinned_transport_resolver_rejects_private_metadata_and_mixed_dns(addresses):
    from app.core.public_https import UnsafeEndpointError, resolve_public_addresses

    records = [(2, 1, 6, "", (address, 443)) for address in addresses]
    with patch("app.core.public_https.socket.getaddrinfo", return_value=records):
        with pytest.raises(UnsafeEndpointError, match="public IP"):
            await resolve_public_addresses("api.example.com")


@pytest.mark.asyncio
async def test_shared_pinned_transport_blocks_dns_rebinding_by_connecting_to_first_validated_ip():
    from app.core.public_https import PublicHTTPSAsyncTransport

    calls = 0
    sent_hosts = []

    async def rebinding_resolver(_host, _port):
        nonlocal calls
        calls += 1
        if calls == 1:
            return (ipaddress.ip_address("93.184.216.34"),)
        return (ipaddress.ip_address("127.0.0.1"),)

    async def capture(request):
        sent_hosts.append(request.url.host)
        return httpx.Response(200, request=request)

    transport = PublicHTTPSAsyncTransport(
        "api.example.com",
        resolver=rebinding_resolver,
        transport=httpx.MockTransport(capture),
    )
    async with httpx.AsyncClient(transport=transport) as client:
        response = await client.get("https://api.example.com/orders")

    assert response.status_code == 200
    assert calls == 1
    assert sent_hosts == ["93.184.216.34"]

def _http_node(**overrides):
    config = {
        "method": "GET", "url": "https://api.example.com/orders/{{input.order_id}}",
        "query_params": [], "headers": [], "body_type": "none", "body": None,
        "auth": {"type": "none"}, "timeout_seconds": 30.0, "outputs": [], "allowed_hosts": [],
    }
    config.update(overrides.pop("http_config", {}))
    node = {"id": "fetch", "type": "http", "output_var": "output", "http_config": config}
    node.update(overrides)
    return node


class _FakeStreamResponse:
    def __init__(self, status_code, body_bytes, encoding="utf-8"):
        self.status_code = status_code
        self._body = body_bytes
        self.encoding = encoding
        self.headers = {"content-type": "application/json"}

    async def aiter_bytes(self):
        yield self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


def _mock_client_streaming(fake_response):
    mock_client = MagicMock()
    mock_client.stream = MagicMock(return_value=fake_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    return mock_client


@pytest.mark.asyncio
async def test_http_step_renders_url_and_returns_status_body_json():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node()
    variables = {"input": {"order_id": "42"}}

    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"result": "shipped"}'))

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client):
        step_values = await _execute_http_step(node, variables)

    assert step_values["status"] == 200
    assert step_values["json"] == {"result": "shipped"}
    assert step_values["output"] == step_values["body"]  # default output_var falls back to body
    call_args = mock_client.stream.call_args
    assert "42" in call_args.args[1]  # url was rendered from {{input.order_id}}


@pytest.mark.asyncio
async def test_http_step_extracts_declared_outputs_via_jmespath():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"outputs": [{"name": "result", "path": "result"}]}, output_var="result")
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"result": "shipped"}'))

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client):
        step_values = await _execute_http_step(node, {"input": {}})

    assert step_values["result"] == "shipped"  # output_var="result" -> primary value keyed under "result"
    assert step_values["outputs"] == {"result": "shipped"}


@pytest.mark.asyncio
async def test_http_step_rejects_unsafe_url_before_making_a_request():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"url": "http://127.0.0.1/admin"})
    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient") as mock_client_cls:
        with pytest.raises(ValueError, match="HTTPS"):
            await _execute_http_step(node, {"input": {}})
        mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_http_step_response_over_size_cap_raises():
    from app.domains.agents.workflows.engine import _execute_http_step, _HTTP_MAX_RESPONSE_BYTES

    node = _http_node()
    oversized = b"x" * (_HTTP_MAX_RESPONSE_BYTES + 1)
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, oversized))

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(ValueError, match="exceeded"):
            await _execute_http_step(node, {"input": {}})


@pytest.mark.asyncio
async def test_http_step_bearer_auth_injects_header_without_leaking_into_step_values():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"auth": {"type": "bearer", "secret_slug": "my-api"}})
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"ok": true}'))

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client), \
         patch("app.domains.agents.workflows.engine._resolve_http_secret", AsyncMock(return_value={"token": "secret-token-value"})):
        step_values = await _execute_http_step(node, {"input": {}})

    call_kwargs = mock_client.stream.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer secret-token-value"
    assert "secret-token-value" not in str(step_values)


@pytest.mark.asyncio
async def test_http_step_missing_secret_field_raises_a_clear_error():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"auth": {"type": "bearer", "secret_slug": "my-api"}})
    with patch("app.domains.agents.workflows.engine._resolve_http_secret", AsyncMock(return_value={})):
        with pytest.raises(ValueError, match="token"):
            await _execute_http_step(node, {"input": {}})


@pytest.mark.asyncio
async def test_http_step_uses_the_shared_pinned_transport_and_disables_redirects():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"url": "https://api.example.com/orders/{{input.order_id}}"})
    variables = {"input": {"order_id": "42"}}
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"ok": true}'))

    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client) as client_cls:
        await _execute_http_step(node, variables)

    call_args = mock_client.stream.call_args
    assert call_args.args[1] == "https://api.example.com/orders/42"
    assert "Host" not in call_args.kwargs["headers"]
    assert client_cls.call_args.kwargs["follow_redirects"] is False
    assert client_cls.call_args.kwargs["transport"].__class__.__name__ == "PublicHTTPSAsyncTransport"


@pytest.mark.asyncio
async def test_http_step_rejects_redirect_response_without_following_it():
    from app.domains.agents.workflows.engine import _execute_http_step

    mock_client = _mock_client_streaming(_FakeStreamResponse(302, b"", encoding="utf-8"))
    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(ValueError, match="redirects"):
            await _execute_http_step(_http_node(), {"input": {"order_id": "42"}})


@pytest.mark.asyncio
async def test_rendered_template_cannot_escape_workflow_host_allowlist():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={
        "url": "https://{{input.host}}/orders",
        "allowed_hosts": ["api.example.com"],
    })
    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient") as mock_client_cls:
        with pytest.raises(ValueError, match="allowlist"):
            await _execute_http_step(node, {"input": {"host": "attacker.example"}})
        mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_http_step_records_safe_request_metadata_without_url_query_or_body():
    from app.domains.agents.workflows.engine import _execute_http_step

    node = _http_node(http_config={"url": "https://api.example.com/orders?token={{input.token}}"})
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"ok": true}'))
    with patch("app.domains.agents.workflows.engine.httpx.AsyncClient", return_value=mock_client):
        result = await _execute_http_step(node, {"input": {"order_id": "42", "token": "secret"}})

    assert result["_http_audit"] == {
        "host": "api.example.com",
        "method": "GET",
        "status": 200,
        "duration_ms": result["_http_audit"]["duration_ms"],
        "size_bytes": len(b'{"ok": true}'),
    }
    assert "secret" not in str(result["_http_audit"])
