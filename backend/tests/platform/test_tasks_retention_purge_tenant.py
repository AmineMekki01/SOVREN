"""Postgres-backed test for the tenant-purge Celery task's async body.

Needs real Postgres (not the SQLite fixture used elsewhere) because the
thing actually under test is whether deleting the `Tenant` row cascades
correctly under RLS -- SQLite in these tests has no FK enforcement at all,
so it would never catch a broken cascade.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.pg


async def test_purge_tenant_removes_tenant_and_cascaded_rows(pg_session_factory):
    from app.models import Tenant, User
    from app.models.user import UserRole
    from app.domains.platform.tasks import _purge_tenant

    tenant_id = uuid.uuid4()
    async with pg_session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="purge-test", name="Purge Test"))
        await session.flush()
        session.add(
            User(
                tenant_id=tenant_id,
                email="purge-user@example.com",
                password_hash="x",
                role=UserRole.USER,
            )
        )
        await session.commit()

    mock_qdrant = MagicMock()
    mock_qdrant.delete = AsyncMock()

    with (
        patch("app.db.celery_session.get_celery_session_factory", return_value=pg_session_factory),
        patch("app.domains.agents.services.memory._get_raw_qdrant", return_value=mock_qdrant),
        patch("app.domains.usage.services.langfuse_admin.purge_tenant_traces", return_value=0) as mock_traces,
    ):
        await _purge_tenant(tenant_id)

    mock_traces.assert_called_once_with(tenant_id)
    assert mock_qdrant.delete.call_count == 2  # both collections
    # Regression: the filter must be scoped to this tenant_id explicitly,
    # on the raw client -- not an empty (match-all) filter relying on
    # TenantScopedQdrant's ambient-context injection.
    for call in mock_qdrant.delete.call_args_list:
        points_selector = call.kwargs["points_selector"]
        assert points_selector.must[0].key == "tenant_id"
        assert points_selector.must[0].match.value == str(tenant_id)

    async with pg_session_factory() as session:
        assert await session.get(Tenant, tenant_id) is None
        remaining_user = await session.scalar(
            select(User).where(User.tenant_id == tenant_id)
        )
        assert remaining_user is None


async def test_purge_tenant_stops_before_postgres_delete_if_traces_purge_fails(pg_session_factory):
    """Langfuse purge is the first step and must raise, not swallow, its own
    failure -- otherwise the tenant's Postgres rows would be gone while its
    traces (real customer content) are still sitting in Langfuse."""
    from app.models import Tenant
    from app.domains.platform.tasks import _purge_tenant

    tenant_id = uuid.uuid4()
    async with pg_session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="purge-fail-test", name="Purge Fail Test"))
        await session.commit()

    with patch(
        "app.domains.usage.services.langfuse_admin.purge_tenant_traces",
        side_effect=RuntimeError("Langfuse unreachable"),
    ):
        with pytest.raises(RuntimeError):
            await _purge_tenant(tenant_id)

    async with pg_session_factory() as session:
        assert await session.get(Tenant, tenant_id) is not None
