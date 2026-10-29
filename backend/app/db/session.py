from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant_context import get_current_tenant

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


_TENANT_KEY = "rls_tenant_id"


@event.listens_for(Session, "after_begin")
def _apply_tenant_scope(session: Session, transaction, connection) -> None:
    """Re-apply the RLS scoping at the start of every transaction the session
    opens, not just its first one.

    `SET LOCAL ROLE` and `set_config(..., true)` are transaction-scoped, so
    applying them once when the session opened left every handler that calls
    `commit()` and keeps querying running the rest of the request as the
    connection's login role with no `app.tenant_id` -- which owns the tables
    and, wherever that role is a superuser, bypasses RLS entirely. Inserts
    still landed correctly (the auto-stamp below reads the ContextVar, not the
    database), so nothing failed and the tail of the request was silently
    unscoped. This fires again on the implicit BEGIN after each commit.

    Keyed off `session.info` rather than the ContextVar so that opting in is
    explicit: `get_platform_db` deliberately runs unscoped and must stay that
    way even when a tenant happens to be in context.
    """
    tenant_id = session.info.get(_TENANT_KEY)
    if tenant_id is None or connection.dialect.name != "postgresql":
        return
    connection.execute(text("SET LOCAL ROLE app_rls"))
    connection.execute(
        text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": str(tenant_id)}
    )


@event.listens_for(Session, "before_flush")
def _stamp_tenant_id(session: Session, flush_context, instances) -> None:
    """Auto-stamp tenant_id on new tenant-owned rows from the request context,
    so create-paths stay tenant-unaware and RLS WITH CHECK always passes."""
    tenant_id = get_current_tenant()
    if tenant_id is None:
        return
    for obj in session.new:
        if hasattr(obj, "tenant_id") and getattr(obj, "tenant_id", None) is None:
            obj.tenant_id = tenant_id


async def get_platform_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield a session that is NOT scoped by Row-Level Security.

    This is used for platform-level queries that need to see all tenants. We intentionally bypass RLS here to allow platform admins to query across tenants.
    """
    async with async_session_factory() as session:
        from app.domains.platform.services.catalogue_store import catalogue_scope
        async with catalogue_scope(session, force=True):
            yield session


@asynccontextmanager
async def tenant_scoped_session() -> AsyncGenerator[AsyncSession, None]:
    """A session scoped to whatever tenant is currently in context: RLS is
    enforced (SET LOCAL ROLE app_rls + app.tenant_id) and the before_flush
    auto-stamp above has a tenant_id to fill in on new rows.

    Extracted from `get_db` so entry points that never go through FastAPI's
    dependency injection -- notably the WebSocket chat endpoint -- can get the
    same scoping. chat_ws.py used to open sessions via async_session_factory()
    directly, and TenantMiddleware only ever sets context for ASGI scope
    type "http", never "websocket" -- so that whole path ran with NO tenant in
    context at all: no RLS, and no auto-stamp, so every Message insert on it
    failed a NOT NULL constraint. Use this (or get_db, for HTTP) rather than
    the raw session factory anywhere a tenant should be enforced.

    The tenant is pinned here and the scoping itself is emitted per
    transaction by `_apply_tenant_scope` above, so it survives commits.
    """
    async with async_session_factory() as session:
        tenant_id = get_current_tenant()
        if tenant_id is not None:
            session.info[_TENANT_KEY] = tenant_id
        from app.domains.platform.services.catalogue_store import catalogue_scope
        async with catalogue_scope(session):
            yield session


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Yield an async database session for dependency injection.

    Tenant-scoped via `tenant_scoped_session` when a tenant is in context (set
    from the JWT by TenantMiddleware for HTTP requests). Unauthenticated
    requests (no tenant) run unscoped.
    """
    async with tenant_scoped_session() as session:
        from app.domains.platform.services.catalogue_store import catalogue_scope
        async with catalogue_scope(session, force=True):
            yield session
