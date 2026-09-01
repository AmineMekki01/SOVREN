import pytest


def test_ssrf_guard_rejects_non_http_scheme():
    from app.domains.agents.workflows import _check_ssrf_safe

    with pytest.raises(ValueError, match="scheme"):
        _check_ssrf_safe("ftp://example.com/file")


def test_ssrf_guard_rejects_loopback():
    from app.domains.agents.workflows import _check_ssrf_safe

    with pytest.raises(ValueError, match="disallowed"):
        _check_ssrf_safe("http://127.0.0.1:8000/admin")


def test_ssrf_guard_rejects_cloud_metadata_address():
    from app.domains.agents.workflows import _check_ssrf_safe

    with pytest.raises(ValueError, match="disallowed"):
        _check_ssrf_safe("http://169.254.169.254/latest/meta-data/")


def test_ssrf_guard_rejects_private_rfc1918_address():
    from app.domains.agents.workflows import _check_ssrf_safe

    with pytest.raises(ValueError, match="disallowed"):
        _check_ssrf_safe("http://10.0.0.5/internal")


def test_ssrf_guard_allows_a_public_address():
    from app.domains.agents.workflows import _check_ssrf_safe

    # 93.184.216.34 is example.com's long-standing public IP; resolving a
    # literal IP avoids a real DNS lookup being required for this assertion.
    _check_ssrf_safe("http://93.184.216.34/")


def test_ssrf_guard_pins_a_hostname_url_to_the_resolved_ip():
    """The real request must connect to the exact address this check
    resolved, not re-resolve the hostname itself -- otherwise a DNS record
    that changes between the check and the real connect (DNS rebinding:
    safe IP for the check, private/metadata IP for the real request) walks
    straight past this guard."""
    from unittest.mock import patch

    from app.domains.agents.workflows import _check_ssrf_safe

    with patch("app.domains.agents.workflows.socket.getaddrinfo") as mock_resolve:
        mock_resolve.return_value = [(2, 1, 6, "", ("93.184.216.34", 0))]
        pinned = _check_ssrf_safe("https://api.example.com/orders/42?x=1")

    mock_resolve.assert_called_once_with("api.example.com", None)
    assert pinned == "https://93.184.216.34/orders/42?x=1"


def test_ssrf_guard_pins_and_preserves_an_explicit_port():
    from unittest.mock import patch

    from app.domains.agents.workflows import _check_ssrf_safe

    with patch("app.domains.agents.workflows.socket.getaddrinfo") as mock_resolve:
        mock_resolve.return_value = [(2, 1, 6, "", ("93.184.216.34", 0))]
        pinned = _check_ssrf_safe("https://api.example.com:8443/orders")

    assert pinned == "https://93.184.216.34:8443/orders"


from unittest.mock import AsyncMock, MagicMock, patch


def _http_node(**overrides):
    config = {
        "method": "GET", "url": "http://93.184.216.34/orders/{{input.order_id}}",
        "query_params": [], "headers": [], "body_type": "none", "body": None,
        "auth": {"type": "none"}, "timeout_seconds": 30.0, "outputs": [],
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
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node()
    variables = {"input": {"order_id": "42"}}

    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"result": "shipped"}'))

    with patch("app.domains.agents.workflows.httpx.AsyncClient", return_value=mock_client):
        step_values = await _execute_http_step(node, variables)

    assert step_values["status"] == 200
    assert step_values["json"] == {"result": "shipped"}
    assert step_values["output"] == step_values["body"]  # default output_var falls back to body
    call_args = mock_client.stream.call_args
    assert "42" in call_args.args[1]  # url was rendered from {{input.order_id}}


@pytest.mark.asyncio
async def test_http_step_extracts_declared_outputs_via_jmespath():
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node(http_config={"outputs": [{"name": "result", "path": "result"}]}, output_var="result")
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"result": "shipped"}'))

    with patch("app.domains.agents.workflows.httpx.AsyncClient", return_value=mock_client):
        step_values = await _execute_http_step(node, {"input": {}})

    assert step_values["result"] == "shipped"  # output_var="result" -> primary value keyed under "result"
    assert step_values["outputs"] == {"result": "shipped"}


@pytest.mark.asyncio
async def test_http_step_rejects_unsafe_url_before_making_a_request():
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node(http_config={"url": "http://127.0.0.1/admin"})
    with patch("app.domains.agents.workflows.httpx.AsyncClient") as mock_client_cls:
        with pytest.raises(ValueError, match="disallowed"):
            await _execute_http_step(node, {"input": {}})
        mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_http_step_response_over_size_cap_raises():
    from app.domains.agents.workflows import _execute_http_step, _HTTP_MAX_RESPONSE_BYTES

    node = _http_node()
    oversized = b"x" * (_HTTP_MAX_RESPONSE_BYTES + 1)
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, oversized))

    with patch("app.domains.agents.workflows.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(ValueError, match="exceeded"):
            await _execute_http_step(node, {"input": {}})


@pytest.mark.asyncio
async def test_http_step_bearer_auth_injects_header_without_leaking_into_step_values():
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node(http_config={"auth": {"type": "bearer", "secret_slug": "my-api"}})
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"ok": true}'))

    with patch("app.domains.agents.workflows.httpx.AsyncClient", return_value=mock_client), \
         patch("app.domains.agents.workflows._resolve_http_secret", AsyncMock(return_value={"token": "secret-token-value"})):
        step_values = await _execute_http_step(node, {"input": {}})

    call_kwargs = mock_client.stream.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer secret-token-value"
    assert "secret-token-value" not in str(step_values)


@pytest.mark.asyncio
async def test_http_step_missing_secret_field_raises_a_clear_error():
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node(http_config={"auth": {"type": "bearer", "secret_slug": "my-api"}})
    with patch("app.domains.agents.workflows._resolve_http_secret", AsyncMock(return_value={})):
        with pytest.raises(ValueError, match="token"):
            await _execute_http_step(node, {"input": {}})


@pytest.mark.asyncio
async def test_http_step_connects_to_the_pinned_ip_not_the_original_hostname():
    """End-to-end: the actual outgoing request must target the IP the SSRF
    check resolved, with the original hostname carried over as the Host
    header and TLS SNI -- not the original hostname URL, which httpx would
    re-resolve independently at connect time (the DNS-rebinding TOCTOU this
    guards against)."""
    from app.domains.agents.workflows import _execute_http_step

    node = _http_node(http_config={"url": "https://api.example.com/orders/{{input.order_id}}"})
    variables = {"input": {"order_id": "42"}}
    mock_client = _mock_client_streaming(_FakeStreamResponse(200, b'{"ok": true}'))

    with patch("app.domains.agents.workflows.socket.getaddrinfo") as mock_resolve, \
         patch("app.domains.agents.workflows.httpx.AsyncClient", return_value=mock_client):
        mock_resolve.return_value = [(2, 1, 6, "", ("93.184.216.34", 0))]
        await _execute_http_step(node, variables)

    call_args = mock_client.stream.call_args
    assert call_args.args[1] == "https://93.184.216.34/orders/42"
    assert call_args.kwargs["headers"]["Host"] == "api.example.com"
    assert call_args.kwargs["extensions"] == {"sni_hostname": "api.example.com"}
