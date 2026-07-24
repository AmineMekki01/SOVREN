"""Tests for the audit log service (app.domains.usage.services.audit)."""

import pytest

from app.models.audit_log import AuditLog
from app.domains.usage.services.audit import record_audit

pytestmark = pytest.mark.asyncio


async def test_record_audit_creates_a_row(session_factory):
    async with session_factory() as session:
        entry = await record_audit(
            session,
            actor_email="admin@example.com",
            actor_user_id=None,
            action="secret.create",
            target_type="secret",
            target_id="s3-uploads",
        )
        await session.commit()
        assert entry.id is not None

    async with session_factory() as session:
        row = await session.get(AuditLog, entry.id)
        assert row.actor_email == "admin@example.com"
        assert row.action == "secret.create"
        assert row.target_type == "secret"
        assert row.target_id == "s3-uploads"


async def test_record_audit_stamps_tenant_id_from_context(session_factory):
    from tests.conftest import DEFAULT_TEST_TENANT

    async with session_factory() as session:
        entry = await record_audit(
            session, actor_email="a@b.com", actor_user_id=None,
            action="secret.create", target_type="secret",
        )
        await session.commit()

    async with session_factory() as session:
        row = await session.get(AuditLog, entry.id)
        assert row.tenant_id == DEFAULT_TEST_TENANT


async def test_record_audit_extra_fields_are_stored(session_factory):
    """Arbitrary keyword args become the extra JSON blob, for details
    specific to one action type (e.g. which fields changed)."""
    async with session_factory() as session:
        entry = await record_audit(
            session, actor_email="a@b.com", actor_user_id=None,
            action="agent.publish", target_type="agent", target_id="hr",
            version_number=3,
        )
        await session.commit()

    async with session_factory() as session:
        row = await session.get(AuditLog, entry.id)
        assert row.extra == {"version_number": 3}
