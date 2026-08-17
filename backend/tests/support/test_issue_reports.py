"""Tenant admins report issues to Sovren staff; staff triage across every
tenant. The tenant-facing side is RLS-scoped like everything else a customer
admin creates -- a tenant only ever sees its own reports. Staff use the
unscoped platform plane, same pattern as the tenant roster."""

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


@pytest.fixture
async def other_tenant_admin_headers(client, session_factory) -> dict[str, str]:
    import uuid as _uuid

    from app.core.security import hash_password
    from app.models import Tenant

    async with session_factory() as session:
        tenant = Tenant(id=_uuid.uuid4(), slug="other-co", name="Other Co")
        session.add(tenant)
        await session.flush()
        user = User(
            email="admin@other.example.com",
            password_hash=hash_password("password123"),
            role=UserRole.ADMIN,
            tenant_id=tenant.id,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


@pytest.mark.asyncio
async def test_tenant_admin_can_create_and_list_own_issue_reports(client, admin_headers):
    r = await client.post(
        "/api/issue-reports",
        headers=admin_headers,
        json={"subject": "Sync stuck", "description": "Notion source has been syncing for 2 days"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["subject"] == "Sync stuck"
    assert body["status"] == "open"

    r = await client.get("/api/issue-reports", headers=admin_headers)
    assert r.status_code == 200
    assert len(r.json()) == 1


@pytest.mark.asyncio
async def test_create_issue_report_with_conversation_id(client, admin_headers, session_factory):
    import uuid as _uuid

    from sqlalchemy import select

    from app.models import Conversation, User

    async with session_factory() as session:
        reporter = (await session.execute(select(User).where(User.email == "admin@example.com"))).scalar_one()
        convo = Conversation(id=_uuid.uuid4(), user_id=reporter.id, title="Chat that broke")
        session.add(convo)
        await session.commit()
        convo_id = convo.id

    r = await client.post(
        "/api/issue-reports",
        headers=admin_headers,
        json={"subject": "Chat is broken", "description": "...", "conversation_id": str(convo_id)},
    )
    assert r.status_code == 201
    assert r.json()["conversation_id"] == str(convo_id)


@pytest.mark.asyncio
async def test_create_issue_report_rejects_a_conversation_owned_by_another_user(
    client, admin_headers, session_factory
):
    """conversation_id is attacker-controllable input -- a tenant admin
    shouldn't be able to attach someone else's conversation to their report
    just by guessing/enumerating an id."""
    import uuid as _uuid

    from app.core.security import hash_password
    from app.models import Conversation, User
    from app.models.user import UserRole

    async with session_factory() as session:
        other_user = User(
            email="colleague@example.com", password_hash=hash_password("password123"), role=UserRole.USER
        )
        session.add(other_user)
        await session.flush()
        convo = Conversation(id=_uuid.uuid4(), user_id=other_user.id, title="Not yours")
        session.add(convo)
        await session.commit()
        convo_id = convo.id

    r = await client.post(
        "/api/issue-reports",
        headers=admin_headers,
        json={"subject": "x", "description": "y", "conversation_id": str(convo_id)},
    )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_create_issue_report_is_rate_limited(client, admin_headers, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_actions", "2/minute")

    for _ in range(2):
        r = await client.post(
            "/api/issue-reports", headers=admin_headers,
            json={"subject": "x", "description": "y"},
        )
        assert r.status_code == 201

    r = await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "x", "description": "y"},
    )
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_issue_report_is_stamped_with_the_reporting_tenant(
    client, session_factory, other_tenant_admin_headers
):
    """Cross-tenant list isolation itself is Postgres RLS's job -- proven
    generically against real Postgres in test_rls_isolation.py and re-verified
    directly for this table (RLS blocked a cross-tenant read: 0 rows visible).
    The SQLite harness used here has no RLS to enforce it, so what this test
    can and should pin is the part that IS real Python: the row gets stamped
    with the reporting tenant's own id, not left null or defaulted."""
    import uuid as _uuid

    from app.models import IssueReport, Tenant

    r = await client.post(
        "/api/issue-reports",
        headers=other_tenant_admin_headers,
        json={"subject": "Other tenant's problem", "description": "..."},
    )
    assert r.status_code == 201

    async with session_factory() as s:
        row = await s.get(IssueReport, _uuid.UUID(r.json()["id"]))
        tenant = await s.get(Tenant, row.tenant_id)
        assert tenant.slug == "other-co"


@pytest.mark.asyncio
async def test_issue_report_out_includes_reporter_email_and_public_flag(client, admin_headers):
    """Regression test: the reporting tenant's own admins previously had no
    way to see who (within their own tenant) filed a report, or whether
    staff had promoted it to a "known issue"."""
    created = (await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "x", "description": "y"},
    )).json()
    assert created["reported_by_email"] == "admin@example.com"
    assert created["is_public"] is False

    r = await client.get("/api/issue-reports", headers=admin_headers)
    assert r.json()[0]["reported_by_email"] == "admin@example.com"
    assert r.json()[0]["is_public"] is False

    r = await client.get(f"/api/issue-reports/{created['id']}", headers=admin_headers)
    assert r.json()["reported_by_email"] == "admin@example.com"


@pytest.mark.asyncio
async def test_regular_user_cannot_file_an_issue_report(client, auth_headers):
    r = await client.post(
        "/api/issue-reports",
        headers=auth_headers,
        json={"subject": "x", "description": "y"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_tenant_admin_cannot_list_or_get_another_tenants_report(
    client, admin_headers, other_tenant_admin_headers
):
    """Belt-and-suspenders check for the explicit tenant_id filter added
    alongside the RLS policy: unlike test_issue_report_is_stamped_with_the_
    reporting_tenant above, this is enforceable even in the RLS-less SQLite
    test harness, since the isolation here no longer depends on RLS alone."""
    created = (await client.post(
        "/api/issue-reports", headers=other_tenant_admin_headers,
        json={"subject": "Other tenant's private report", "description": "..."},
    )).json()

    r = await client.get("/api/issue-reports", headers=admin_headers)
    assert r.json() == []

    r = await client.get(f"/api/issue-reports/{created['id']}", headers=admin_headers)
    assert r.status_code == 404


@pytest.fixture
async def default_tenant_row(session_factory):
    """admin_headers/staff_headers create users under DEFAULT_TEST_TENANT but
    (unlike other_tenant_admin_headers) never insert a matching tenants row --
    fine for RLS-scoped queries, but the platform join needs a real row to
    join against (mirrors test_platform_tenants.py's a_tenant fixture)."""
    from tests.conftest import DEFAULT_TEST_TENANT

    from app.models import Tenant

    async with session_factory() as session:
        session.add(Tenant(id=DEFAULT_TEST_TENANT, slug="default-test", name="Default Test Co"))
        await session.commit()


@pytest.mark.asyncio
async def test_platform_staff_sees_reports_across_tenants_with_context(
    client, admin_headers, other_tenant_admin_headers, staff_headers, default_tenant_row
):
    await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "From tenant A", "description": "..."},
    )
    await client.post(
        "/api/issue-reports", headers=other_tenant_admin_headers,
        json={"subject": "From tenant B", "description": "..."},
    )

    r = await client.get("/api/platform/issue-reports", headers=staff_headers)
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 2
    subjects = {row["subject"] for row in rows}
    assert subjects == {"From tenant A", "From tenant B"}
    for row in rows:
        assert row["tenant_name"]
        assert row["reported_by_email"]


@pytest.mark.asyncio
async def test_platform_staff_sees_the_conversation_id_on_a_report(
    client, admin_headers, staff_headers, default_tenant_row, session_factory
):
    import uuid as _uuid

    from sqlalchemy import select

    from app.models import Conversation, User

    async with session_factory() as session:
        reporter = (await session.execute(select(User).where(User.email == "admin@example.com"))).scalar_one()
        convo = Conversation(id=_uuid.uuid4(), user_id=reporter.id, title="Broken chat")
        session.add(convo)
        await session.commit()
        convo_id = convo.id

    await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "Chat is broken", "description": "...", "conversation_id": str(convo_id)},
    )

    r = await client.get("/api/platform/issue-reports", headers=staff_headers)
    assert r.status_code == 200
    assert r.json()[0]["conversation_id"] == str(convo_id)


@pytest.mark.asyncio
async def test_regular_tenant_admin_cannot_reach_platform_issue_reports(client, admin_headers):
    r = await client.get("/api/platform/issue-reports", headers=admin_headers)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_platform_staff_can_update_issue_report_status(client, admin_headers, staff_headers):
    created = (await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "Broken thing", "description": "..."},
    )).json()

    r = await client.patch(
        f"/api/platform/issue-reports/{created['id']}",
        headers=staff_headers,
        json={"status": "investigating"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "investigating"

    r = await client.get("/api/issue-reports", headers=admin_headers)
    assert r.json()[0]["status"] == "investigating"


@pytest.mark.asyncio
async def test_own_reports_can_be_filtered_by_status(client, admin_headers, staff_headers):
    created = (await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "Open one", "description": "..."},
    )).json()
    await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "Also open", "description": "..."},
    )
    await client.patch(
        f"/api/platform/issue-reports/{created['id']}",
        headers=staff_headers, json={"status": "resolved"},
    )

    r = await client.get("/api/issue-reports?status=resolved", headers=admin_headers)
    assert [row["subject"] for row in r.json()] == ["Open one"]

    r = await client.get("/api/issue-reports?status=open", headers=admin_headers)
    assert [row["subject"] for row in r.json()] == ["Also open"]


@pytest.mark.asyncio
async def test_known_issues_are_hidden_until_staff_flags_them_public(
    client, admin_headers, other_tenant_admin_headers, staff_headers
):
    """A report is invisible to other tenants until staff marks it public --
    at which point every tenant admin (including a different one entirely)
    sees it, but with no tenant_id/reported_by_email in the response."""
    created = (await client.post(
        "/api/issue-reports", headers=other_tenant_admin_headers,
        json={"subject": "Qdrant slow for everyone", "description": "..."},
    )).json()

    r = await client.get("/api/issue-reports/known", headers=admin_headers)
    assert r.json() == []

    r = await client.patch(
        f"/api/platform/issue-reports/{created['id']}/visibility",
        headers=staff_headers, json={"is_public": True},
    )
    assert r.status_code == 200
    assert r.json()["is_public"] is True

    r = await client.get("/api/issue-reports/known", headers=admin_headers)
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["subject"] == "Qdrant slow for everyone"
    assert "tenant_id" not in rows[0]
    assert "reported_by_email" not in rows[0]


@pytest.mark.asyncio
async def test_known_issues_can_be_filtered_by_status(client, admin_headers, staff_headers):
    created = (await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "Known and investigating", "description": "..."},
    )).json()
    await client.patch(
        f"/api/platform/issue-reports/{created['id']}/visibility",
        headers=staff_headers, json={"is_public": True},
    )
    await client.patch(
        f"/api/platform/issue-reports/{created['id']}",
        headers=staff_headers, json={"status": "investigating"},
    )

    r = await client.get("/api/issue-reports/known?status=investigating", headers=admin_headers)
    assert len(r.json()) == 1

    r = await client.get("/api/issue-reports/known?status=resolved", headers=admin_headers)
    assert r.json() == []


@pytest.mark.asyncio
async def test_regular_tenant_admin_cannot_toggle_visibility(client, admin_headers):
    created = (await client.post(
        "/api/issue-reports", headers=admin_headers,
        json={"subject": "x", "description": "y"},
    )).json()
    r = await client.patch(
        f"/api/platform/issue-reports/{created['id']}/visibility",
        headers=admin_headers, json={"is_public": True},
    )
    assert r.status_code == 403
