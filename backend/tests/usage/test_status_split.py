"""admin_status.py used to return raw Postgres/Qdrant/Redis health to any
tenant admin -- shared infrastructure a customer can't act on and shouldn't
see. That block moved to platform_status.py, gated to platform staff only;
/admin/status now returns just this tenant's own knowledge sources and
connectors (RLS-scoped, same as everywhere else)."""

import pytest

from app.core.security import create_access_token
from app.models.user import User, UserRole


@pytest.fixture
async def staff_headers(client, session_factory) -> dict[str, str]:
    from app.core.security import hash_password

    async with session_factory() as session:
        user = User(
            email="staff@sovren.fr",
            password_hash=hash_password("password123"),
            role=UserRole.ADMIN,
            is_platform_staff=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


@pytest.mark.asyncio
async def test_tenant_admin_status_has_no_infrastructure_details(client, admin_headers):
    """A customer admin must not see our shared Postgres/Qdrant/Redis health."""
    r = await client.get("/api/admin/status", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert "services" not in body
    assert "knowledge_sources" in body
    assert "connectors" in body


@pytest.mark.asyncio
async def test_platform_status_requires_platform_staff(client, admin_headers):
    """A regular tenant admin (not platform staff) must be rejected."""
    r = await client.get("/api/platform/status", headers=admin_headers)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_platform_staff_sees_infrastructure_health(client, staff_headers):
    r = await client.get("/api/platform/status", headers=staff_headers)
    assert r.status_code == 200
    body = r.json()
    assert set(body["services"].keys()) == {"database", "qdrant", "redis"}
