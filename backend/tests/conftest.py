import os


os.environ["RATE_LIMIT_STORAGE_URI"] = "memory://"

pytest_plugins = ["tests.conftest_pg"]

# RATE_LIMIT_STORAGE_URI must be set before importing the application.
# ruff: noqa: E402
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db, get_platform_db
from app.main import app as fastapi_app
import app.models  # noqa: F401  # register every model on Base.metadata
from app.models.user import User, UserRole
from app.clients import email as _email_module
from app.celery_app import celery_app as _celery_app

# Tasks enqueued by tests must never reach a real broker, where a running
# development worker would pick them up and fail on fixture IDs.
_celery_app.conf.update(broker_url="memory://", result_backend="cache+memory://")

DEFAULT_TEST_TENANT = __import__("uuid").UUID("00000000-0000-0000-0000-000000000001")


def seed_runtime(runtime, agent_registry, graph, tenant_id=DEFAULT_TEST_TENANT):
    """Install a hand-built registry/graph on an AgentRuntime as if it had
    compiled them for `tenant_id`.

    In production a runtime compiles each tenant's graph from that tenant's own
    rows on first use; tests build their registries in memory instead, so they
    seed the pair directly. Marking the checkpointer ready is what keeps
    get_runtime from returning 503 without a real Postgres pool.
    """
    runtime._checkpointer_ready = True
    runtime._tenant_graphs[tenant_id] = (agent_registry, graph)
    return runtime


_REAL_EMAIL_SEND = _email_module._send


@pytest.fixture(autouse=True)
def _cookie_secure_off(monkeypatch):
    """The test client speaks http, and a Secure cookie is never stored over
    http, so leaving the production default on would empty the cookie jar and
    break every test that follows a session across requests. Pinned here rather
    than inherited from the container's COOKIE_SECURE so the suite behaves the
    same in CI. The tests that care about the flag set it themselves and read
    the Set-Cookie header directly.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "cookie_secure", False)
    yield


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

    monkeypatch.setattr("app.clients.email._send", _fake_send)


@pytest.fixture
def real_send(monkeypatch):
    """Opt out of the _no_real_email safety net for tests that unit-test
    _send itself against a faked httpx client (no real network involved)."""
    monkeypatch.setattr(_email_module, "_send", _REAL_EMAIL_SEND)


@pytest.fixture(autouse=True)
def _no_real_qdrant(monkeypatch):
    """Same story as _no_real_email but for agent memory: QDRANT_URL and
    SCW_SECRET_KEY in this container point at the real dev Qdrant instance and
    live Scaleway embeddings credentials, so any memory.py test that doesn't
    mock these itself would silently read/write the real "agent_memories"
    collection with throwaway fixture data. Stubbing the getters (rather than
    the classes) makes every call a safe no-op by default; tests that assert on
    the actual Qdrant payload patch these same getters themselves, which simply
    overrides this stub for their own scope."""
    from unittest.mock import AsyncMock, MagicMock

    from app.domains.knowledge.services.embeddings import EMBED_DIM

    raw_client = MagicMock()
    raw_client.get_collections = AsyncMock(return_value=MagicMock(collections=[]))
    raw_client.create_collection = AsyncMock()
    raw_client.create_payload_index = AsyncMock()

    scoped_client = MagicMock()
    scoped_client.search = AsyncMock(return_value=[])
    scoped_client.upsert = AsyncMock()
    scoped_client.delete = AsyncMock()

    embeddings = MagicMock()
    embeddings.aembed_query = AsyncMock(return_value=[0.0] * EMBED_DIM)

    monkeypatch.setattr("app.domains.agents.services.memory._get_raw_qdrant", lambda: raw_client)
    monkeypatch.setattr("app.domains.agents.services.memory._get_qdrant", lambda: scoped_client)
    monkeypatch.setattr("app.domains.agents.services.memory._get_embeddings", lambda: embeddings)


@pytest.fixture(autouse=True)
def _credit_check_uses_test_db(monkeypatch, session_factory):
    """check_and_reserve_credit (app/domains/chat/services/credits.py) opens
    its own DB session via tenant_scoped_session() outside FastAPI's
    dependency injection, same as ws.py/Celery tasks (see
    TenantMiddleware's docstring). Without this, every SSE/WS chat test
    that reaches it hits the real production-configured engine directly;
    its connections are bound to whichever event loop first opened them,
    and pytest-asyncio's fresh event loop per test occasionally recycles
    one from an already-closed loop, surfacing as a spurious RuntimeError
    deep inside an otherwise-unrelated test.

    The credit-exhausted/threshold path also fans out through
    send_credit_alert -> notify_tenant_admins, which opens its own session
    via a separate tenant_scoped_session binding in dispatch.py -- patching
    only credits_module leaves that one hitting the real DB, so both must
    be patched here."""
    from app.domains.chat.services import credits as credits_module
    from app.domains.notifications.services import dispatch as dispatch_module

    monkeypatch.setattr(credits_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr(dispatch_module, "tenant_scoped_session", session_factory)


@pytest.fixture(autouse=True)
def _agent_model_resolution_uses_test_db(monkeypatch, session_factory):
    """resolve_agent_model / _resolve_platform_model (app/domains/agents/llm.py)
    do their own local `from app.db.session import tenant_scoped_session`
    inside the function body, a fresh lookup on app.db.session itself, not
    a name any other module's monkeypatch (chat_module, credits_module, ...)
    can reach.

    Patches async_session_factory, the primitive tenant_scoped_session's real
    body calls internally (not tenant_scoped_session itself), so its existing
    dialect check (skip the RLS SET LOCAL ROLE SQL for SQLite, apply it for
    real Postgres) stays intact. That matters because several pg-marked
    tests (test_admin_usage.py's retention tests) already re-patch just
    async_session_factory to pg_session_factory and rely on
    tenant_scoped_session's unmodified body to pick it up, replacing the
    whole function here would silently strand them on SQLite instead."""
    import app.db.session as db_session_module

    monkeypatch.setattr(db_session_module, "async_session_factory", session_factory)


@pytest.fixture(autouse=True)
def _titles_never_call_a_model(monkeypatch):
    """Background title generation otherwise attempts a real provider call and
    a catalogue read on the shared SQLite connection while the stream is still
    persisting its answer; that race intermittently lost the assistant message.
    Tests that exercise titles patch generate_title themselves."""
    from app.domains.chat.services import titles

    async def fallback_title(first_message: str) -> str:
        return titles._truncate(first_message)

    monkeypatch.setattr(titles, "generate_title", fallback_title)


@pytest.fixture
async def db_engine(tmp_path):
    # One file per test with a real pool: every session gets its own
    # connection, as in production. A single shared in-memory connection let
    # one session's rollback discard another session's uncommitted writes.
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fast_concurrent_sqlite(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=OFF")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    # Detached work (titles, usage, memory) must not outlive the database it
    # writes to, or it fails the next test's setup or this teardown.
    from app.domains.agents.background import _BACKGROUND_TASKS, drain_background
    if await drain_background(timeout=5):
        for task in list(_BACKGROUND_TASKS):
            task.cancel()
    await engine.dispose()


@pytest.fixture
async def catalogue_snapshot(db_engine):
    """Use real catalogue rows for model/routing tests, without provider traffic."""
    from app.domains.platform.services.catalogue_bootstrap import seed_catalogue
    from app.domains.platform.services.catalogue_store import clear_catalogue_cache, load_catalogue
    clear_catalogue_cache()
    async with db_engine.begin() as connection:
        await connection.run_sync(seed_catalogue)
    async with async_sessionmaker(db_engine)() as session:
        return await load_catalogue(session)


@pytest.fixture(autouse=True)
def _database_catalogue_context(catalogue_snapshot):
    from app.domains.agents.runtime.catalogue import _snapshot
    token = _snapshot.set(catalogue_snapshot)
    yield
    _snapshot.reset(token)


@pytest.fixture
def session_factory(db_engine):
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
async def client(db_engine, session_factory) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        async with session_factory() as session:
            from app.domains.platform.services.catalogue_store import catalogue_scope
            async with catalogue_scope(session, force=True):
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
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def admin_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("admin@example.com", "password123", role=UserRole.ADMIN)
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def ai_admin_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("ai-admin@example.com", "password123", role=UserRole.AI_ADMIN)
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def analyst_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("analyst@example.com", "password123", role=UserRole.ANALYST)
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def other_headers(client, create_test_user) -> dict[str, str]:
    user = await create_test_user("other@example.com", "password123")
    from app.core.security import create_access_token
    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}
