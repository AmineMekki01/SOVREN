import pytest

from app.core.security import create_access_token
from app.models import Notification

pytestmark = pytest.mark.asyncio


async def test_list_notifications_returns_only_the_current_users_own(client, create_test_user, session_factory):
    user = await create_test_user("notif-owner@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}

    async with session_factory() as session:
        session.add(Notification(
            tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
            title="80% used", body="body",
        ))
        await session.commit()

    res = await client.get("/api/notifications", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0]["title"] == "80% used"
    assert body[0]["read_at"] is None


async def test_mark_notification_read(client, create_test_user, session_factory):
    user = await create_test_user("notif-owner2@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}

    async with session_factory() as session:
        notif = Notification(
            tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
            title="80% used", body="body",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)
        notif_id = notif.id

    res = await client.post(f"/api/notifications/{notif_id}/read", headers=headers)
    assert res.status_code == 200

    res2 = await client.get("/api/notifications", headers=headers)
    assert res2.json()[0]["read_at"] is not None
