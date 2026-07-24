"""Tests for the public access-request endpoint (marketing site lead capture)."""
import pytest
from sqlalchemy import select

from app.models import AccessRequest


async def test_anonymous_visitor_can_submit(client, session_factory):
    """The whole point: no account, no tenant, still able to ask for access."""
    resp = await client.post(
        "/api/access-requests",
        json={
            "company": "Acme SA",
            "full_name": "Marie Dupont",
            "email": "Marie@Acme.com",
            "job_title": "DSI",
            "message": "Nous cherchons une IA souveraine.",
            "locale": "fr",
        },
    )
    assert resp.status_code == 201
    assert resp.json() == {"received": True}

    async with session_factory() as s:
        row = await s.scalar(select(AccessRequest))
    assert row.company == "Acme SA"
    assert row.email == "marie@acme.com"
    assert row.locale == "fr"
    assert row.status == "new"


async def test_optional_fields_may_be_omitted(client, session_factory):
    resp = await client.post(
        "/api/access-requests",
        json={"company": "Globex", "full_name": "Jane Doe", "email": "jane@globex.com"},
    )
    assert resp.status_code == 201

    async with session_factory() as s:
        row = await s.scalar(select(AccessRequest))
    assert row.job_title is None
    assert row.message is None
    assert row.locale == "fr"


async def test_invalid_email_is_rejected(client):
    resp = await client.post(
        "/api/access-requests",
        json={"company": "X", "full_name": "Y", "email": "not-an-email"},
    )
    assert resp.status_code == 422


async def test_missing_company_is_rejected(client):
    resp = await client.post(
        "/api/access-requests",
        json={"full_name": "Y", "email": "y@example.com"},
    )
    assert resp.status_code == 422


async def test_submit_sends_acknowledgement_to_requester(client, monkeypatch):
    acked = {}

    async def fake_ack(req):
        acked["email"] = req.email
        acked["company"] = req.company
        return True

    async def fake_notify(req):
        return True

    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_acknowledgement", fake_ack
    )
    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_notification", fake_notify
    )

    resp = await client.post(
        "/api/access-requests",
        json={"company": "Acme SA", "full_name": "Marie Dupont", "email": "marie@acme.com"},
    )
    assert resp.status_code == 201
    assert acked["email"] == "marie@acme.com"
    assert acked["company"] == "Acme SA"


async def test_submit_sends_internal_notification(client, monkeypatch):
    notified = {}

    async def fake_ack(req):
        return True

    async def fake_notify(req):
        notified["email"] = req.email
        return True

    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_acknowledgement", fake_ack
    )
    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_notification", fake_notify
    )

    resp = await client.post(
        "/api/access-requests",
        json={"company": "Globex", "full_name": "Jane Doe", "email": "jane@globex.com"},
    )
    assert resp.status_code == 201
    assert notified["email"] == "jane@globex.com"


async def test_submit_succeeds_even_if_email_sending_fails(client, monkeypatch):
    """Email is a side effect of lead capture, not a precondition -- a
    misconfigured/down email provider must never block the actual lead
    from being recorded."""

    async def fake_send_that_fails(req):
        return False

    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_acknowledgement", fake_send_that_fails
    )
    monkeypatch.setattr(
        "app.domains.platform.routers.access_requests.send_access_request_notification", fake_send_that_fails
    )

    resp = await client.post(
        "/api/access-requests",
        json={"company": "Initech", "full_name": "Peter", "email": "peter@initech.com"},
    )
    assert resp.status_code == 201


async def test_blank_optional_strings_stored_as_null(client, session_factory):
    """Empty text inputs from the form should not become empty strings in the DB."""
    resp = await client.post(
        "/api/access-requests",
        json={
            "company": "Initech",
            "full_name": "Peter",
            "email": "peter@initech.com",
            "job_title": "   ",
            "message": "",
        },
    )
    assert resp.status_code == 201

    async with session_factory() as s:
        row = await s.scalar(select(AccessRequest))
    assert row.job_title is None
    assert row.message is None



@pytest.fixture
async def staff_headers(client, session_factory):
    """A Sovren staff account — the only identity allowed to read leads."""
    from app.core.security import create_access_token, hash_password
    from app.models.user import User, UserRole

    async with session_factory() as s:
        user = User(
            email="staff@sovren.fr",
            password_hash=hash_password("password123"),
            role=UserRole.ADMIN,
            is_platform_staff=True,
        )
        s.add(user)
        await s.commit()
        await s.refresh(user)
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


async def _submit(client, company="Acme", email="marie@acme.com"):
    resp = await client.post(
        "/api/access-requests",
        json={"company": company, "full_name": "Marie", "email": email},
    )
    assert resp.status_code == 201


async def test_staff_can_list_requests(client, staff_headers):
    await _submit(client)
    resp = await client.get("/api/platform/access-requests", headers=staff_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["company"] == "Acme"
    assert body[0]["status"] == "new"


async def test_customer_admin_cannot_read_leads(client, admin_headers):
    """The whole reason for the staff flag: a customer's admin must never see
    other companies' leads."""
    await _submit(client)
    resp = await client.get("/api/platform/access-requests", headers=admin_headers)
    assert resp.status_code == 403


async def test_plain_user_cannot_read_leads(client, auth_headers):
    await _submit(client)
    assert (await client.get("/api/platform/access-requests", headers=auth_headers)).status_code == 403


async def test_anonymous_cannot_read_leads(client):
    await _submit(client)
    assert (await client.get("/api/platform/access-requests")).status_code == 401


async def test_public_router_exposes_no_read_endpoint(client):
    """The public prefix accepts submissions only — reading leads lives entirely
    under /api/platform/*, so there is no unauthenticated surface to slip on."""
    resp = await client.get("/api/access-requests")
    assert resp.status_code == 405  # method not allowed, not a 200 of everyone's leads


async def test_staff_can_move_request_through_triage(client, staff_headers):
    await _submit(client)
    listed = (await client.get("/api/platform/access-requests", headers=staff_headers)).json()
    rid = listed[0]["id"]

    resp = await client.patch(
        f"/api/platform/access-requests/{rid}", headers=staff_headers, json={"status": "contacted"}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "contacted"


async def test_status_filter(client, staff_headers):
    await _submit(client, company="Acme", email="a@acme.com")
    await _submit(client, company="Globex", email="b@globex.com")
    listed = (await client.get("/api/platform/access-requests", headers=staff_headers)).json()
    await client.patch(
        f"/api/platform/access-requests/{listed[0]['id']}", headers=staff_headers,
        json={"status": "declined"},
    )
    resp = await client.get("/api/platform/access-requests?status=new", headers=staff_headers)
    assert resp.status_code == 200
    assert all(r["status"] == "new" for r in resp.json())


async def test_invalid_status_rejected(client, staff_headers):
    await _submit(client)
    listed = (await client.get("/api/platform/access-requests", headers=staff_headers)).json()
    resp = await client.patch(
        f"/api/platform/access-requests/{listed[0]['id']}", headers=staff_headers,
        json={"status": "whatever"},
    )
    assert resp.status_code == 422
