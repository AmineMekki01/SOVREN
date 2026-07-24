import os


os.environ["RATE_LIMIT_STORAGE_URI"] = "memory://"

pytest_plugins = ["tests.conftest_pg"]

from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db, get_platform_db
from app.main import app as fastapi_app
import app.models  # register models on Base.metadata
from app.models.user import User, UserRole
from app.integrations import email as _email_module

DEFAULT_TEST_TENANT = __import__("uuid").UUID("00000000-0000-0000-0000-000000000001")

# Captured at collection time, before _no_real_email ever runs, so `real_send`
# has the genuine function to restore rather than whatever the autouse fixture
# most recently swapped in.
_REAL_EMAIL_SEND = _email_module._send


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """The limiter's in-memory counters are process-global, so without this a
    test that posts a few times leaves later tests hitting 429."""
    from app.core.rate_limit import limiter

    try:
        limiter._limiter.storage.reset()
    except Exception:
        pass
    yield


@pytest.fixture(autouse=True)
def _default_tenant_context():
    """Give every test a tenant in context so tenant_id auto-stamping works,
    mirroring how get_current_user sets it per request in production."""
    from app.core.tenant_context import set_current_tenant, reset_current_tenant
    token = set_current_tenant(DEFAULT_TEST_TENANT)
    yield
    reset_current_tenant(token)


@pytest.fixture(autouse=True)
def _no_real_email(monkeypatch):
    """The test container runs with live Scaleway TEM credentials (same .env
    as dev/prod), so any test that exercises an email-sending code path
    without its own mock fires a real transactional email. This bit us: a
    routine `pytest` run sent a dozen real sends to test fixture addresses
    (marie@acme.com, jane@globex.com, ...) via the live provider. Patching
    the one low-level network call every send_* helper funnels through
    makes that impossible regardless of whether an individual test
    remembers to mock it."""
    async def _fake_send(**kwargs):
        return True

    monkeypatch.setattr("app.integrations.email._send", _fake_send)


@pytest.fixture
def real_send(monkeypatch):
    """Opt out of the _no_real_email safety net for tests that unit-test
    _send itself against a faked httpx client (no real network involved)."""
    monkeypatch.setattr(_email_module, "_send", _REAL_EMAIL_SEND)


@pytest.fixture
async def db_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(db_engine):
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
async def client(db_engine, session_factory) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        async with session_factory() as session:
            yield session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_platform_db] = override_get_db
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    fastapi_app.dependency_overrides.clear()


@pytest.fixture
async def create_test_user(session_factory):
    async def _create(email: str, password: str, role: UserRole = UserRole.USER):
        async with session_factory() as session:
            user = User(
                email=email.lower(),
                password_hash=hash_password(password),
                role=role,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return user
    return _create


@pytest.fixture
async def auth_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("tester@example.com", "password123")
    from app.core.security import create_access_token
    # tenant_id must be on the token itself: TenantMiddleware reads the JWT
    # claim directly (it never sees the contextvar the fixture above set), and
    # now fails the request closed if a Bearer token carries no tenant_id.
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def admin_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("admin@example.com", "password123", role=UserRole.ADMIN)
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def other_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("other@example.com", "password123")
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}
