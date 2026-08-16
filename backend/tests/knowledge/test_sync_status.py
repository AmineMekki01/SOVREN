"""Tests for the shared knowledge-sync status updater (used by s3.py,
gdrive.py, notion.py -- see status.py's module docstring)."""

import pytest

from app.domains.knowledge.sync.status import update_source_status
from app.models import KnowledgeSource

pytestmark = pytest.mark.asyncio


async def _seed_source(session_factory, slug="src-1", status="syncing"):
    async with session_factory() as session:
        session.add(KnowledgeSource(slug=slug, name="Source", source_type="s3", status=status))
        await session.commit()


async def test_ready_status_downgrades_to_partial_when_error_count_is_nonzero(monkeypatch, session_factory):
    """Regression: a sync that completes but skips some items used to still
    report status="ready" with no trace of the failures anywhere."""
    monkeypatch.setattr("app.db.celery_session.tenant_scoped_session", session_factory)
    await _seed_source(session_factory)

    await update_source_status("src-1", 42, status="ready", error_count=3)

    async with session_factory() as session:
        from sqlalchemy import select
        source = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "src-1"))
        assert source.status == "partial"
        assert source.chunk_count == 42
        assert source.error_count == 3


async def test_ready_status_stays_ready_when_nothing_failed(monkeypatch, session_factory):
    monkeypatch.setattr("app.db.celery_session.tenant_scoped_session", session_factory)
    await _seed_source(session_factory)

    await update_source_status("src-1", 10, status="ready", error_count=0)

    async with session_factory() as session:
        from sqlalchemy import select
        source = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "src-1"))
        assert source.status == "ready"
        assert source.error_count == 0


async def test_explicit_error_status_is_not_overridden_by_the_partial_downgrade(monkeypatch, session_factory):
    """A whole-sync failure (status="error") must pass through as-is --
    only a requested "ready" gets downgraded to "partial"."""
    monkeypatch.setattr("app.db.celery_session.tenant_scoped_session", session_factory)
    await _seed_source(session_factory)

    await update_source_status("src-1", 0, status="error", error_count=0)

    async with session_factory() as session:
        from sqlalchemy import select
        source = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "src-1"))
        assert source.status == "error"
