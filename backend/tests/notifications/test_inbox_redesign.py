from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.domains.notifications.services import dispatch, email_outbox, platform_events
from app.models import (
    AccessRequest, IssueReport, Notification, NotificationBatch, NotificationEmailDelivery,
    NotificationPreference, TenantCreditPlan, User, UserRole,
)

pytestmark = pytest.mark.asyncio


async def test_inbox_has_exact_count_and_stable_cursor(client, create_test_user, session_factory):
    user = await create_test_user("inbox-cursor@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}
    async with session_factory() as db:
        for index in range(55):
            db.add(Notification(tenant_id=user.tenant_id, user_id=user.id, category="user",
                                type="announcement", title=f"Notice {index}", body="body"))
        await db.commit()
    first = (await client.get("/api/notifications/inbox?category=user&limit=20", headers=headers)).json()
    assert len(first["items"]) == 20
    assert first["unread_count"] == 55
    second = (await client.get(
        "/api/notifications/inbox", params={"category": "user", "limit": 20, "cursor": first["next_cursor"]},
        headers=headers,
    )).json()
    assert len(second["items"]) == 20
    assert not ({row["id"] for row in first["items"]} & {row["id"] for row in second["items"]})
    assert second["unread_count"] == 55
    bad = await client.get("/api/notifications/inbox?cursor=not-base64", headers=headers)
    assert bad.status_code == 422


async def test_unread_excludes_resolved_and_expired_but_keeps_history(client, create_test_user, session_factory):
    user = await create_test_user("inbox-state@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}
    async with session_factory() as db:
        for name, options in (
            ("active", {}),
            ("resolved", {"resolved_at": datetime.now(UTC)}),
            ("expired", {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}),
        ):
            db.add(Notification(tenant_id=user.tenant_id, user_id=user.id, category="admin",
                                type="credit_threshold", title=name, body="body", **options))
        await db.commit()
    inbox = (await client.get("/api/notifications/inbox?category=admin", headers=headers)).json()
    assert len(inbox["items"]) == 3
    assert inbox["unread_count"] == 1
    unread = (await client.get("/api/notifications/inbox?category=admin&unread_only=true", headers=headers)).json()
    assert [row["title"] for row in unread["items"]] == ["active"]


async def test_notification_detail_is_recipient_scoped(client, create_test_user, session_factory):
    first = await create_test_user("inbox-detail-a@example.com", "password123")
    other = await create_test_user("inbox-detail-b@example.com", "password123")
    async with session_factory() as db:
        item = Notification(tenant_id=first.tenant_id, user_id=first.id, category="user",
                            type="announcement", title="Only mine", body="body")
        db.add(item)
        await db.commit()
        item_id = item.id
    first_headers = {"Authorization": f"Bearer {create_access_token(first.id, first.role, first.tenant_id)}"}
    other_headers = {"Authorization": f"Bearer {create_access_token(other.id, other.role, other.tenant_id)}"}
    assert (await client.get(f"/api/notifications/{item_id}", headers=first_headers)).status_code == 200
    assert (await client.get(f"/api/notifications/{item_id}", headers=other_headers)).status_code == 404


async def test_non_staff_cannot_read_platform_inbox(client, create_test_user):
    user = await create_test_user("not-staff@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}
    assert (await client.get("/api/notifications/inbox?category=platform", headers=headers)).status_code == 403


async def test_preferences_route_is_not_shadowed_by_detail_route(client, create_test_user):
    user = await create_test_user("inbox-prefs@example.com", "password123")
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}
    response = await client.get("/api/notifications/preferences", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "in_app_announcements": True,
        "email_announcements": False,
        "email_credit_alerts": True,
    }


async def test_broadcast_preview_counts_only_active_inbox_recipients(client, create_test_user, session_factory):
    admin = await create_test_user("preview-admin@example.com", "password123", role=UserRole.ADMIN)
    opted_out = await create_test_user("preview-opt-out@example.com", "password123")
    inactive = await create_test_user("preview-inactive@example.com", "password123")
    async with session_factory() as db:
        db.add(NotificationPreference(tenant_id=opted_out.tenant_id, user_id=opted_out.id,
                                      in_app_announcements=False, email_announcements=True))
        row = await db.get(User, inactive.id)
        row.is_active = False
        await db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role, admin.tenant_id)}"}
    response = await client.get("/api/notifications/broadcast/preview", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"recipients": 1}


async def test_prior_month_credit_alert_resolves_without_marking_read(session_factory, create_test_user, monkeypatch):
    from app.domains.notifications.services import lifecycle

    monkeypatch.setattr(lifecycle, "tenant_scoped_session", session_factory)
    user = await create_test_user("prior-month-alert@example.com", "password123", role=UserRole.ADMIN)
    old = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(seconds=1)
    async with session_factory() as db:
        db.add(TenantCreditPlan(tenant_id=user.tenant_id, monthly_credits=0))
        db.add(Notification(tenant_id=user.tenant_id, user_id=user.id, category="admin", type="credit_exhausted",
                            title="Old limit", body="body", created_at=old))
        await db.commit()
    assert await lifecycle.resolve_stale_credit_alerts(user.tenant_id) == 1
    async with session_factory() as db:
        item = await db.scalar(select(Notification))
    assert item.resolved_at is not None
    assert item.read_at is None


async def test_announcement_opt_out_and_idempotency(session_factory, create_test_user, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    first = await create_test_user("inbox-announce-a@example.com", "password123")
    second = await create_test_user("inbox-announce-b@example.com", "password123")
    async with session_factory() as db:
        db.add(NotificationPreference(tenant_id=second.tenant_id, user_id=second.id,
                                      in_app_announcements=False, email_announcements=False))
        await db.commit()
    kwargs = dict(type="announcement", title="Update", body="Details", idempotency_key="send-1")
    recipients = await dispatch.notify_tenant_users(first.tenant_id, **kwargs)
    assert [user.id for user in recipients] == [first.id]
    await dispatch.notify_tenant_users(first.tenant_id, **kwargs)
    async with session_factory() as db:
        assert await db.scalar(select(func.count(Notification.id))) == 1
        assert await db.scalar(select(func.count(NotificationBatch.id))) == 1
        batch = await db.scalar(select(NotificationBatch))
        assert batch.idempotency_key.startswith("tenant:user:")
    with pytest.raises(HTTPException) as exc:
        await dispatch.notify_tenant_users(first.tenant_id, **{**kwargs, "body": "Changed"})
    assert exc.value.status_code == 409


async def test_announcement_email_can_be_enabled_without_inbox(session_factory, create_test_user, monkeypatch):
    monkeypatch.setattr(dispatch, "tenant_scoped_session", session_factory)
    monkeypatch.setattr(email_outbox, "tenant_scoped_session", session_factory)
    user = await create_test_user("inbox-email-only@example.com", "password123")
    async with session_factory() as db:
        db.add(NotificationPreference(tenant_id=user.tenant_id, user_id=user.id,
                                      in_app_announcements=False, email_announcements=True))
        await db.commit()
    recipients = await dispatch.notify_tenant_users(user.tenant_id, type="announcement", title="News", body="<p>Body</p>")
    assert recipients == []
    sender = AsyncMock(return_value=True)
    monkeypatch.setattr(email_outbox, "send_plain_email", sender)
    assert await email_outbox.process_due_emails(user.tenant_id) == 1
    sender.assert_awaited_once_with(to_email=user.email, subject="News", body_text="Body")
    async with session_factory() as db:
        assert await db.scalar(select(func.count(Notification.id))) == 0
        delivery = await db.scalar(select(NotificationEmailDelivery))
        assert delivery.notification_id is None
        assert delivery.status == "sent"


async def test_email_outbox_retries_then_sends(session_factory, create_test_user, monkeypatch):
    monkeypatch.setattr(email_outbox, "tenant_scoped_session", session_factory)
    user = await create_test_user("inbox-email@example.com", "password123", role=UserRole.ADMIN)
    async with session_factory() as db:
        notice = Notification(tenant_id=user.tenant_id, user_id=user.id, category="admin",
                              type="credit_threshold", title="Alert", body="Body")
        db.add(notice)
        await db.flush()
        db.add(NotificationEmailDelivery(tenant_id=user.tenant_id, user_id=user.id, notification_id=notice.id))
        await db.commit()
    sender = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(email_outbox, "send_credit_alert_email", sender)
    assert await email_outbox.process_due_emails(user.tenant_id) == 1
    async with session_factory() as db:
        delivery = await db.scalar(select(NotificationEmailDelivery))
        assert delivery.status == "retry"
        delivery.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()
    assert await email_outbox.process_due_emails(user.tenant_id) == 1
    async with session_factory() as db:
        delivery = await db.scalar(select(NotificationEmailDelivery))
        assert delivery.status == "sent"
        assert delivery.attempts == 2
    assert sender.await_count == 2


async def test_platform_events_are_metadata_only_and_idempotent(session_factory, create_test_user, monkeypatch):
    monkeypatch.setattr(platform_events, "get_celery_session_factory", lambda: session_factory)
    staff_a = await create_test_user("platform-staff-a@example.com", "password123", role=UserRole.ADMIN)
    staff_b = await create_test_user("platform-staff-b@example.com", "password123", role=UserRole.ADMIN)
    async with session_factory() as db:
        for user in (staff_a, staff_b):
            row = await db.get(User, user.id)
            row.is_platform_staff = True
        db.add(AccessRequest(company="Private Co", full_name="Private Name", email="private@example.com",
                             message="Private access message"))
        db.add(IssueReport(tenant_id=staff_a.tenant_id, reported_by_user_id=staff_a.id,
                           subject="Secret issue", description="Private details"))
        await db.commit()
    assert await platform_events.reconcile_platform_events() == 4
    assert await platform_events.reconcile_platform_events() == 0
    async with session_factory() as db:
        rows = (await db.scalars(select(Notification).where(Notification.category == "platform"))).all()
    assert len(rows) == 4
    assert {row.user_id for row in rows} == {staff_a.id, staff_b.id}
    assert all("Private" not in row.body and "Secret" not in row.body for row in rows)
    async with session_factory() as db:
        request = await db.scalar(select(AccessRequest))
        request.status = "contacted"
        await db.commit()
    assert await platform_events.reconcile_platform_events() == 0
    async with session_factory() as db:
        rows = (await db.scalars(select(Notification).where(Notification.category == "platform"))).all()
    assert sum(row.resolved_at is not None for row in rows) == 2
    assert all(row.read_at is None for row in rows)
