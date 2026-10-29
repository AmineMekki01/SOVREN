"""Shared async DB engine and event loop for Celery tasks."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings

logger = logging.getLogger(__name__)

_engine = None
_session_factory = None
_loop: asyncio.AbstractEventLoop | None = None


def _ensure_loop() -> asyncio.AbstractEventLoop:
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
    return _loop


def _ensure_session_factory() -> async_sessionmaker:
    global _engine, _session_factory
    if _session_factory is None:
        _engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _session_factory


def run_async(coro):
    """Run *coro* on the persistent Celery event loop.

    Replaces ``asyncio.run(coro)`` in Celery tasks so that the same
    event loop and DB connection pool are reused across invocations.
    """
    loop = _ensure_loop()
    _ensure_session_factory()
    async def scoped():
        from app.domains.platform.services.catalogue_store import catalogue_scope
        try:
            async with _ensure_session_factory()() as db:
                async with catalogue_scope(db):
                    return await coro
        finally:
            if hasattr(coro, "close"):
                coro.close()
    return loop.run_until_complete(scoped())


def get_celery_session_factory() -> async_sessionmaker:
    """Return the shared session factory for use inside async task code."""
    return _ensure_session_factory()


async def iter_active_tenant_ids() -> list:
    """Return the ids of all active tenants, for per-tenant task fan-out."""
    from sqlalchemy import select

    from app.models.tenant import Tenant

    factory = _ensure_session_factory()
    async with factory() as session:
        rows = await session.execute(select(Tenant.id).where(Tenant.status == "active"))
        return [r[0] for r in rows.all()]


def tenant_scoped_session():
    """Async context manager yielding a session scoped to the current tenant
    (SET LOCAL ROLE app_rls + app.tenant_id), so RLS applies inside Celery just
    like in a web request. Requires a tenant in context (set by TenantTask).

    Pins the tenant on the session; the scoping itself is emitted per
    transaction by `_apply_tenant_scope` in db/session.py, whose listener is
    registered on the Session class and so covers these sessions too."""
    from contextlib import asynccontextmanager

    from app.core.tenant_context import get_current_tenant
    from app.db.session import _TENANT_KEY

    @asynccontextmanager
    async def _cm():
        factory = get_celery_session_factory()
        async with factory() as session:
            tid = get_current_tenant()
            if tid is not None:
                session.info[_TENANT_KEY] = tid
            yield session

    return _cm()


async def dispose_celery_engine() -> None:
    """Dispose the cached engine. Call on Celery worker shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
