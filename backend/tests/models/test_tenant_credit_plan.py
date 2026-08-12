import uuid

import pytest

from app.models import Notification, Tenant, TenantCreditPlan, User, UserRole

pytestmark = pytest.mark.asyncio


async def test_tenant_credit_plan_persists_with_defaults(session_factory):
    async with session_factory() as session:
        tenant = Tenant(slug="acme", name="Acme")
        session.add(tenant)
        await session.flush()

        plan = TenantCreditPlan(tenant_id=tenant.id, monthly_credits=10_000)
        session.add(plan)
        await session.commit()
        await session.refresh(plan)

    assert plan.alert_threshold_pct == 80
    assert plan.overage_enabled is False
    assert plan.threshold_alerted_at is None
    assert plan.cutoff_alerted_at is None


async def test_notification_persists(session_factory):
    async with session_factory() as session:
        tenant = Tenant(slug="acme2", name="Acme2")
        session.add(tenant)
        await session.flush()
        user = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email="admin@acme.example",
            password_hash="x", role=UserRole.ADMIN,
        )
        session.add(user)
        await session.flush()

        notif = Notification(
            tenant_id=tenant.id, user_id=user.id, type="credit_threshold",
            title="80% of credits used", body="Your organization has used 80% of its monthly credits.",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)

    assert notif.read_at is None
    assert notif.type == "credit_threshold"
