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
    """
    async with async_session_factory() as session:
        tenant_id = get_current_tenant()
        if tenant_id is not None and session.bind.dialect.name == "postgresql":
            await session.execute(text("SET LOCAL ROLE app_rls"))
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant_id)},
            )
        yield session


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Yield an async database session for dependency injection.

    Tenant-scoped via `tenant_scoped_session` when a tenant is in context (set
    from the JWT by TenantMiddleware for HTTP requests). Unauthenticated
    requests (no tenant) run unscoped.
    """
    async with tenant_scoped_session() as session:
        yield session
