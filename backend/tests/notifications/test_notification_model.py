import pytest

from app.models import Notification

pytestmark = pytest.mark.asyncio


async def test_notification_defaults_to_admin_category(session_factory, create_test_user):
    user = await create_test_user("notif-model-1@example.com", "password123")

    async with session_factory() as session:
        notif = Notification(
            tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
            title="t", body="b",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)

    assert notif.category == "admin"


async def test_notification_accepts_user_category(session_factory, create_test_user):
    user = await create_test_user("notif-model-2@example.com", "password123")

    async with session_factory() as session:
        notif = Notification(
            tenant_id=user.tenant_id, user_id=user.id, category="user",
            type="announcement", title="t", body="b",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)

    assert notif.category == "user"


async def test_notification_agent_slug_defaults_to_none(session_factory, create_test_user):
    user = await create_test_user("notif-model-3@example.com", "password123")

    async with session_factory() as session:
        notif = Notification(
            tenant_id=user.tenant_id, user_id=user.id, type="credit_threshold",
            title="t", body="b",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)

    assert notif.agent_slug is None


async def test_notification_accepts_agent_slug(session_factory, create_test_user):
    user = await create_test_user("notif-model-4@example.com", "password123")

    async with session_factory() as session:
        notif = Notification(
            tenant_id=user.tenant_id, user_id=user.id, category="user", type="announcement",
            title="t", body="b", agent_slug="legal_contract",
        )
        session.add(notif)
        await session.commit()
        await session.refresh(notif)

    assert notif.agent_slug == "legal_contract"
