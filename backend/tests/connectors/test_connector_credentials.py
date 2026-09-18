"""Tests for connector management API. Connectors reference a Secret for credentials."""

import pytest
from cryptography.fernet import Fernet

from app.core.config import settings
from app.models import Connector

pytestmark = pytest.mark.asyncio


async def _create_s3_secret(client, admin_headers, slug="s3-secret", **creds) -> str:
    """Create an s3-type secret and return its id."""
    credentials = {"access_key": "AKIA...", "secret_key": "secret", "region": "eu-west-3", **creds}
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": slug, "name": "S3 Secret", "secret_type": "s3", "credentials": credentials},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def test_list_connectors_admin_only(client, auth_headers):
    res = await client.get("/api/admin/connectors", headers=auth_headers)
    assert res.status_code == 403


async def test_create_and_list_connectors(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers)
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "my-s3", "name": "My S3", "connector_type": "s3", "secret_id": secret_id},
    )
    assert res.status_code == 201, res.text
    assert res.json()["slug"] == "my-s3"
    assert "credentials" not in res.json()

    listed = await client.get("/api/admin/connectors", headers=admin_headers)
    assert listed.status_code == 200
    assert any(c["slug"] == "my-s3" for c in listed.json())


async def test_create_connector_type_mismatch(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="mismatch-secret")
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "bad-type", "name": "Bad", "connector_type": "notion", "secret_id": secret_id},
    )
    assert res.status_code == 400


async def test_create_connector_is_audited(client, admin_headers, monkeypatch, session_factory):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="audited-conn-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "audited-conn", "name": "Audited", "connector_type": "s3", "secret_id": secret_id},
    )

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "connector.create")
        )
        assert entry is not None
        assert entry.target_id == "audited-conn"


async def test_delete_connector_is_audited(client, admin_headers, monkeypatch, session_factory):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="to-delete-conn-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "to-delete-conn", "name": "To Delete", "connector_type": "s3", "secret_id": secret_id},
    )
    await client.delete("/api/admin/connectors/to-delete-conn", headers=admin_headers)

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "connector.delete")
        )
        assert entry is not None
        assert entry.target_id == "to-delete-conn"


async def test_create_duplicate_slug(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="dup-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "dup", "name": "Dup", "connector_type": "s3", "secret_id": secret_id},
    )
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "dup", "name": "Dup2", "connector_type": "s3", "secret_id": secret_id},
    )
    assert res.status_code == 409


async def test_create_connector_encrypts_credentials(client, admin_headers, monkeypatch, session_factory):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_key", key)
    secret_id = await _create_s3_secret(client, admin_headers, slug="enc-secret", secret_key="my-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "enc-test", "name": "Enc", "connector_type": "s3", "secret_id": secret_id},
    )
    async with session_factory() as session:
        from sqlalchemy import select
        from app.models import Secret

        secret = await session.scalar(select(Secret).where(Secret.slug == "enc-secret"))
        assert secret is not None
        assert secret.credentials_encrypted != "my-secret"
        assert "my-secret" not in secret.credentials_encrypted


async def test_update_connector_rename_and_repoint(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="rename-secret")
    other_secret_id = await _create_s3_secret(client, admin_headers, slug="other-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "renamable", "name": "Old Name", "connector_type": "s3", "secret_id": secret_id},
    )
    res = await client.patch(
        "/api/admin/connectors/renamable",
        headers=admin_headers,
        json={"name": "New Name", "secret_id": other_secret_id},
    )
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "New Name"
    assert res.json()["secret_id"] == other_secret_id


async def test_delete_connector(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="del-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "del", "name": "Del", "connector_type": "s3", "secret_id": secret_id},
    )
    res = await client.delete("/api/admin/connectors/del", headers=admin_headers)
    assert res.status_code == 204


async def test_delete_nonexistent_connector(client, admin_headers):
    res = await client.delete("/api/admin/connectors/nonexistent", headers=admin_headers)
    assert res.status_code == 404


async def test_delete_connector_blocked_when_referenced_by_upload_settings(
    client, admin_headers, monkeypatch, session_factory
):
    """upload_settings.s3_connector_id is ondelete=SET NULL -- without this
    check, deleting the connector would silently succeed, and the next
    upload would fall back to any other S3 connector instead of failing
    loudly (see uploads.py)."""
    from sqlalchemy import select
    from app.models import UploadSettings

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="upload-in-use-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "upload-in-use", "name": "Upload In Use", "connector_type": "s3", "secret_id": secret_id},
    )

    async with session_factory() as session:
        conn = await session.scalar(select(Connector).where(Connector.slug == "upload-in-use"))
        session.add(UploadSettings(s3_connector_id=conn.id))
        await session.commit()

    res = await client.delete("/api/admin/connectors/upload-in-use", headers=admin_headers)
    assert res.status_code == 409
    assert "upload settings" in res.json()["detail"]

    async with session_factory() as session:
        assert await session.scalar(select(Connector).where(Connector.slug == "upload-in-use")) is not None


async def test_delete_connector_blocked_when_referenced_by_knowledge_source(
    client, admin_headers, monkeypatch, session_factory
):
    """knowledge_sources.connector_id is also ondelete=SET NULL -- same
    silent-orphan risk as upload settings."""
    from sqlalchemy import select
    from app.models import KnowledgeSource

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="ks-in-use-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "ks-in-use", "name": "KS In Use", "connector_type": "s3", "secret_id": secret_id},
    )

    async with session_factory() as session:
        conn = await session.scalar(select(Connector).where(Connector.slug == "ks-in-use"))
        session.add(KnowledgeSource(slug="docs", name="Employee Handbook", source_type="s3", connector_id=conn.id))
        await session.commit()

    res = await client.delete("/api/admin/connectors/ks-in-use", headers=admin_headers)
    assert res.status_code == 409
    assert "Employee Handbook" in res.json()["detail"]

    async with session_factory() as session:
        assert await session.scalar(select(Connector).where(Connector.slug == "ks-in-use")) is not None


async def _create_slack_secret(client, admin_headers, slug="slack-secret") -> str:
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={
            "slug": slug, "name": "Slack Secret", "secret_type": "slack",
            "credentials": {"bot_token": "xoxb-test", "signing_secret": "sig"},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def test_create_connector_rejects_a_non_string_team_id(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_slack_secret(client, admin_headers)
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": "bad-slack", "name": "Bad Slack", "connector_type": "slack",
            "secret_id": secret_id, "config": {"team_id": 12345},
        },
    )
    assert res.status_code == 422
    assert res.json()["code"] == "invalid_request"
    assert "team_id" in res.text


async def test_create_connector_accepts_a_string_team_id(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_slack_secret(client, admin_headers, slug="ok-slack-secret")
    res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": "ok-slack", "name": "OK Slack", "connector_type": "slack",
            "secret_id": secret_id, "config": {"team_id": "T0123"},
        },
    )
    assert res.status_code == 201, res.text


async def _create_notion_secret(client, admin_headers, slug="notion-secret") -> str:
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": slug, "name": "Notion Secret", "secret_type": "notion", "credentials": {"token": "secret_abc"}},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _create_jira_secret(client, admin_headers, slug="jira-secret") -> str:
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={
            "slug": slug, "name": "Jira Secret", "secret_type": "jira",
            "credentials": {"base_url": "https://x.atlassian.net", "email": "a@b.com", "api_token": "tok"},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _create_gdrive_secret(client, admin_headers, slug="gdrive-secret") -> str:
    res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={
            "slug": slug, "name": "GDrive Secret", "secret_type": "gdrive",
            "credentials": {"service_account_json": "{}"},
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _seed_connector_no_secret(session_factory, slug="no-secret", connector_type="s3") -> None:
    async with session_factory() as session:
        session.add(Connector(slug=slug, name=slug, connector_type=connector_type))
        await session.commit()


# ---------------------------------------------------------------------------
# POST /{slug}/test -- live credential test
# ---------------------------------------------------------------------------


async def test_test_connector_not_found(client, admin_headers):
    res = await client.post("/api/admin/connectors/nope/test", headers=admin_headers)
    assert res.status_code == 404


async def test_test_connector_admin_only(client, auth_headers):
    res = await client.post("/api/admin/connectors/x/test", headers=auth_headers)
    assert res.status_code == 403


async def test_test_connector_no_secret_configured(client, admin_headers, session_factory):
    await _seed_connector_no_secret(session_factory, slug="no-secret-s3", connector_type="s3")
    res = await client.post("/api/admin/connectors/no-secret-s3/test", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["detail"] == "The connector is not fully configured."
    assert body["code"] == "invalid_request"
    assert body["retryable"] is False


async def test_test_connector_notion_success(client, admin_headers, monkeypatch):
    from app.domains.connectors.routers import browse as browse_module

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_notion_secret(client, admin_headers)
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "notion1", "name": "Notion", "connector_type": "notion", "secret_id": secret_id},
    )

    class FakeUsers:
        def me(self):
            return {"id": "u1"}

    class FakeClient:
        users = FakeUsers()

    monkeypatch.setattr(browse_module, "Client", lambda auth: FakeClient())

    res = await client.post("/api/admin/connectors/notion1/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}


async def test_test_connector_notion_failure(client, admin_headers, monkeypatch):
    from app.domains.connectors.routers import browse as browse_module

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_notion_secret(client, admin_headers, slug="notion-bad-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "notion-bad", "name": "Notion", "connector_type": "notion", "secret_id": secret_id},
    )

    class FakeUsers:
        def me(self):
            raise RuntimeError("invalid token")

    class FakeClient:
        users = FakeUsers()

    monkeypatch.setattr(browse_module, "Client", lambda auth: FakeClient())

    res = await client.post("/api/admin/connectors/notion-bad/test", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert "invalid token" not in body["detail"]
    assert body["code"] == "provider_unavailable"
    assert body["retryable"] is True


async def test_test_connector_s3_success(client, admin_headers, monkeypatch):
    import app.domains.knowledge.sync.s3 as s3_module

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_s3_secret(client, admin_headers, slug="test-s3-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "test-s3", "name": "S3", "connector_type": "s3", "secret_id": secret_id},
    )

    class FakeS3Client:
        def list_buckets(self):
            return {"Buckets": []}

    monkeypatch.setattr(s3_module, "_get_s3_client", lambda creds: FakeS3Client())

    res = await client.post("/api/admin/connectors/test-s3/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}


async def test_test_connector_jira_success(client, admin_headers, monkeypatch):
    from app.integrations.jira import JiraService

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_jira_secret(client, admin_headers)
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "jira1", "name": "Jira", "connector_type": "jira", "secret_id": secret_id},
    )

    async def fake_get_current_user(self):
        return {"accountId": "acc1"}

    monkeypatch.setattr(JiraService, "get_current_user", fake_get_current_user)

    res = await client.post("/api/admin/connectors/jira1/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}


async def test_test_connector_slack_success(client, admin_headers, monkeypatch):
    from app.integrations.slack import SlackService

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_slack_secret(client, admin_headers, slug="test-slack-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "slack1", "name": "Slack", "connector_type": "slack", "secret_id": secret_id},
    )

    async def fake_test_auth(self):
        return {"ok": True, "team": "T0123"}

    monkeypatch.setattr(SlackService, "test_auth", fake_test_auth)

    res = await client.post("/api/admin/connectors/slack1/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}


async def test_test_connector_gdrive_success(client, admin_headers, monkeypatch):
    import app.domains.knowledge.sync.gdrive as gdrive_module

    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_gdrive_secret(client, admin_headers)
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": "gdrive1", "name": "GDrive", "connector_type": "gdrive", "secret_id": secret_id},
    )

    class FakeAbout:
        def get(self, fields=None):
            return self

        def execute(self):
            return {"user": {"emailAddress": "a@b.com"}}

    class FakeService:
        def about(self):
            return FakeAbout()

    monkeypatch.setattr(gdrive_module, "_get_drive_service", lambda creds_encrypted: FakeService())

    res = await client.post("/api/admin/connectors/gdrive1/test", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}


async def test_update_connector_rejects_a_non_string_team_id(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    secret_id = await _create_slack_secret(client, admin_headers, slug="upd-slack-secret")
    await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={
            "slug": "upd-slack", "name": "Upd Slack", "connector_type": "slack",
            "secret_id": secret_id, "config": {"team_id": "T0123"},
        },
    )
    res = await client.patch(
        "/api/admin/connectors/upd-slack",
        headers=admin_headers,
        json={"config": {"team_id": ["not", "a", "string"]}},
    )
    assert res.status_code == 422
    assert res.json() == {
        "detail": "The connector configuration is invalid.",
        "code": "invalid_request",
        "retryable": False,
    }
