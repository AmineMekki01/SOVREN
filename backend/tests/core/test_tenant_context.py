import uuid


def test_context_roundtrip():
    from app.core.tenant_context import (
        get_current_tenant,
        reset_current_tenant,
        set_current_tenant,
    )

    tid = uuid.uuid4()
    token = set_current_tenant(tid)
    assert get_current_tenant() == tid
    reset_current_tenant(token)


def test_token_carries_tenant_claim():
    from app.core.security import create_access_token, decode_access_token
    uid, tid = uuid.uuid4(), uuid.uuid4()
    token = create_access_token(uid, "user", tid)
    payload = decode_access_token(token)
    assert payload["tenant_id"] == str(tid)
    assert payload["sub"] == str(uid)


async def test_middleware_sets_tenant_from_bearer():
    from app.core.security import create_access_token
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_middleware import TenantMiddleware

    uid, tid = uuid.uuid4(), uuid.uuid4()
    seen = {}

    async def inner_app(scope, receive, send):
        seen["tid"] = get_current_tenant()

    token = create_access_token(uid, "user", tid)
    mw = TenantMiddleware(inner_app)
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]}
    await mw(scope, None, None)
    assert seen["tid"] == tid
    assert get_current_tenant() != tid


def _make_send():
    """A fake ASGI `send` that records what was sent, so we can assert on
    the status code and body of a response the middleware sends directly."""
    messages = []

    async def send(message):
        messages.append(message)

    return send, messages


def _status_of(messages):
    start = next(m for m in messages if m["type"] == "http.response.start")
    return start["status"]


async def test_middleware_rejects_bearer_token_with_no_tenant_claim():
    """Regression: a Bearer token that decodes but has no tenant_id claim used
    to be silently ignored, letting the request proceed with no tenant set at
    all -- which surfaced far downstream as a NOT NULL constraint violation on
    an insert instead of a clear auth error at the edge."""
    from app.core.security import create_access_token
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_middleware import TenantMiddleware

    uid = uuid.uuid4()
    called = {"inner": False}
    ambient = get_current_tenant()

    async def inner_app(scope, receive, send):
        called["inner"] = True

    token = create_access_token(uid, "user", None)
    mw = TenantMiddleware(inner_app)
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]}
    send, messages = _make_send()

    await mw(scope, None, send)

    assert called["inner"] is False, "the downstream app must not run unscoped"
    assert _status_of(messages) == 401
    assert get_current_tenant() == ambient, "rejection must not leak a stray tenant into context"


async def test_middleware_rejects_undecodable_bearer_token():
    """A malformed/garbage token must reject the same way as a missing claim,
    not silently proceed unscoped."""
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_middleware import TenantMiddleware

    called = {"inner": False}
    ambient = get_current_tenant()

    async def inner_app(scope, receive, send):
        called["inner"] = True

    mw = TenantMiddleware(inner_app)
    scope = {"type": "http", "headers": [(b"authorization", b"Bearer not-a-real-jwt")]}
    send, messages = _make_send()

    await mw(scope, None, send)

    assert called["inner"] is False
    assert _status_of(messages) == 401
    assert get_current_tenant() == ambient


async def test_middleware_still_allows_requests_with_no_authorization_header():
    """Public routes (health check, login, access-requests) carry no bearer
    token at all and must keep working unscoped -- only a PRESENT but broken
    token is rejected."""
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_middleware import TenantMiddleware

    called = {"inner": False}
    ambient = get_current_tenant()

    async def inner_app(scope, receive, send):
        called["inner"] = True
        assert get_current_tenant() == ambient, "no header means no change to context"

    mw = TenantMiddleware(inner_app)
    scope = {"type": "http", "headers": []}
    await mw(scope, None, None)

    assert called["inner"] is True
