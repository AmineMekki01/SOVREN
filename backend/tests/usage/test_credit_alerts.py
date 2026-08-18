import uuid
from unittest.mock import AsyncMock

import pytest

from app.domains.notifications.services import dispatch
from app.domains.usage.services import credit_alerts
from app.models import Tenant, User, UserRole

pytestmark = pytest.mark.asyncio


async def test_send_credit_alert_creates_an_admin_category_notification_and_emails_each_admin(
    session_factory, monkeypatch,
):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    send_email = AsyncMock(return_value=True)
    monkeypatch.setattr(credit_alerts, "send_credit_alert_email", send_email)

    async with session_factory() as session:
        tenant = Tenant(slug="acme3", name="Acme3")
        session.add(tenant)
        await session.flush()
        admin = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email="admin@acme.example",
            password_hash="x", role=UserRole.ADMIN,
        )
        member = User(
            id=uuid.uuid4(), tenant_id=tenant.id, email="member@acme.example",
            password_hash="x", role=UserRole.USER,
        )
        session.add_all([admin, member])
        await session.commit()
        tenant_id = tenant.id

    await credit_alerts.send_credit_alert(
        tenant_id, type="credit_threshold", title="80% used", body="Your organization has used 80%.",
    )

    async with session_factory() as session:
        from sqlalchemy import select
        from app.models import Notification
        rows = (await session.scalars(
            select(Notification).where(Notification.tenant_id == tenant_id)
        )).all()

    assert len(rows) == 1
    assert rows[0].user_id == admin.id
    assert rows[0].category == "admin"
    assert rows[0].type == "credit_threshold"
    send_email.assert_called_once_with(to_email="admin@acme.example", to_name=None, title="80% used", body="Your organization has used 80%.")
