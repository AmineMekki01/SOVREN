"""Tests for the read-only admin audit log API."""

import pytest
from cryptography.fernet import Fernet

from app.core.config import settings

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _fernet_key(monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())


async def test_list_audit_log_admin_only(client, auth_headers):
    res = await client.get("/api/admin/audit-log", headers=auth_headers)
    assert res.status_code == 403


async def test_list_audit_log_returns_recorded_entries(client, admin_headers):
    """Creating a secret already writes an audit entry (see test_secrets.py) --
    this proves the read endpoint actually surfaces it."""
    await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "seen-secret", "name": "Seen", "secret_type": "notion", "credentials": {"token": "tok"}},
    )

    res = await client.get("/api/admin/audit-log", headers=admin_headers)
    assert res.status_code == 200
    entries = res.json()
    assert any(e["action"] == "secret.create" and e["target_id"] == "seen-secret" for e in entries)


async def test_list_audit_log_most_recent_first(client, admin_headers):
    await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "first-secret", "name": "First", "secret_type": "notion", "credentials": {"token": "tok"}},
    )
    await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "second-secret", "name": "Second", "secret_type": "notion", "credentials": {"token": "tok"}},
    )

    res = await client.get("/api/admin/audit-log", headers=admin_headers)
    entries = res.json()
    target_ids = [e["target_id"] for e in entries if e["action"] == "secret.create"]
    assert target_ids.index("second-secret") < target_ids.index("first-secret")


async def test_list_audit_log_filters_by_action(client, admin_headers):
    await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "filter-secret", "name": "Filter", "secret_type": "notion", "credentials": {"token": "tok"}},
    )
    await client.delete("/api/admin/secrets/filter-secret", headers=admin_headers)

    res = await client.get(
        "/api/admin/audit-log", headers=admin_headers, params={"action": "secret.delete"}
    )
    entries = res.json()
    assert entries
    assert all(e["action"] == "secret.delete" for e in entries)


async def test_list_audit_log_filters_by_actor(client, admin_headers, create_test_user):
    """Two different admins acting on the same tenant must be distinguishable
    -- this is exactly the "who did this" question the log exists to answer."""
    from app.core.security import create_access_token
    from app.models.user import UserRole

    second_admin = await create_test_user("second-admin@example.com", "password123", role=UserRole.ADMIN)
    second_headers = {
        "Authorization": f"Bearer {create_access_token(second_admin.id, second_admin.role, second_admin.tenant_id)}"
    }

    await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": "actor-one-secret", "name": "One", "secret_type": "notion", "credentials": {"token": "tok"}},
    )
    await client.post(
        "/api/admin/secrets",
        headers=second_headers,
        json={"slug": "actor-two-secret", "name": "Two", "secret_type": "notion", "credentials": {"token": "tok"}},
    )

    res = await client.get(
        "/api/admin/audit-log", headers=admin_headers,
        params={"actor_email": "second-admin@example.com"},
    )
    entries = res.json()
    assert entries
    assert all(e["actor_email"] == "second-admin@example.com" for e in entries)
    assert any(e["target_id"] == "actor-two-secret" for e in entries)
    assert not any(e["target_id"] == "actor-one-secret" for e in entries)
