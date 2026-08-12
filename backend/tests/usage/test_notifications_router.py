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


async def test_list_notifications_supports_pagination(client, create_test_user, session_factory):
    user = await create_test_user("notif-owner3@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}

    async with session_factory() as session:
        for i in range(5):
            session.add(Notification(
                tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
                title=f"notif-{i}", body="body",
            ))
        await session.commit()

    res = await client.get("/api/notifications?limit=2&offset=0", headers=headers)
    assert res.status_code == 200
    assert len(res.json()) == 2

    res2 = await client.get("/api/notifications?limit=2&offset=2", headers=headers)
    assert res2.status_code == 200
    assert len(res2.json()) == 2
    assert {n["title"] for n in res.json()} != {n["title"] for n in res2.json()}


async def test_mark_all_notifications_read(client, create_test_user, session_factory):
    user = await create_test_user("notif-owner4@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}

    async with session_factory() as session:
        for i in range(3):
            session.add(Notification(
                tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
                title=f"notif-{i}", body="body",
            ))
        await session.commit()

    res = await client.post("/api/notifications/mark-all-read", headers=headers)
    assert res.status_code == 200

    res2 = await client.get("/api/notifications", headers=headers)
    assert all(n["read_at"] is not None for n in res2.json())


async def test_mark_all_notifications_read_does_not_touch_other_users(client, create_test_user, session_factory):
    user = await create_test_user("notif-owner5@example.com", "password123")
    other = await create_test_user("notif-owner6@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}

    async with session_factory() as session:
        session.add(Notification(
            tenant_id=other.tenant_id, user_id=other.id, type="credit_threshold",
            title="other's notif", body="body",
        ))
        await session.commit()

    await client.post("/api/notifications/mark-all-read", headers=headers)

    async with session_factory() as session:
        from sqlalchemy import select
        other_notif = await session.scalar(select(Notification).where(Notification.user_id == other.id))
    assert other_notif.read_at is None
