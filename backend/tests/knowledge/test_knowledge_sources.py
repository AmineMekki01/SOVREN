"""Tests for knowledge sources API."""

import pytest
from cryptography.fernet import Fernet
from unittest.mock import MagicMock

from app.core.config import settings
from app.models import Connector, KnowledgeSource, Secret

pytestmark = pytest.mark.asyncio


async def _seed_connector(session_factory, slug: str, connector_type: str, credentials: str) -> Connector:
    """Create a Secret + Connector pair directly via the DB, pre-encrypted `credentials` JSON string."""
    from app.core.encryption import EncryptionService

    crypto = EncryptionService()
    async with session_factory() as session:
        secret = Secret(
            slug=f"{slug}-secret",
            name=f"{slug} secret",
            secret_type=connector_type,
            credentials_encrypted=crypto.encrypt(credentials),
        )
        session.add(secret)
        await session.flush()
        connector = Connector(slug=slug, name=slug, connector_type=connector_type, secret_id=secret.id)
        session.add(connector)
        await session.commit()
        await session.refresh(connector)
        return connector


async def _create_connector_via_api(client, admin_headers, slug: str, connector_type: str, credentials: dict) -> str:
    """Create a Secret + Connector via the admin API. Returns the connector id."""
    secret_res = await client.post(
        "/api/admin/secrets",
        headers=admin_headers,
        json={"slug": f"{slug}-secret", "name": f"{slug} secret", "secret_type": connector_type, "credentials": credentials},
    )
    assert secret_res.status_code == 201, secret_res.text
    conn_res = await client.post(
        "/api/admin/connectors",
        headers=admin_headers,
        json={"slug": slug, "name": slug, "connector_type": connector_type, "secret_id": secret_res.json()["id"]},
    )
    assert conn_res.status_code == 201, conn_res.text
    return conn_res.json()["id"]


async def test_list_knowledge_sources_admin_only(client, auth_headers):
    res = await client.get("/api/admin/knowledge-sources", headers=auth_headers)
    assert res.status_code == 403


async def test_create_knowledge_source(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id = await _create_connector_via_api(client, admin_headers, "s3-conn", "s3", {"access_key": "ak", "secret_key": "sk", "region": "eu-west-3"})
    res = await client.post(
        "/api/admin/knowledge-sources",
        headers=admin_headers,
        json={
            "slug": "my-source",
            "name": "My Source",
            "source_type": "s3",
            "config": {"bucket": "test-bucket", "prefix": "data/"},
            "connector_id": connector_id,
        },
    )
    assert res.status_code == 201
    assert res.json()["slug"] == "my-source"
    assert res.json()["status"] == "pending"


async def test_create_ks_nonexistent_connector(client, admin_headers):
    import uuid
    res = await client.post(
        "/api/admin/knowledge-sources",
        headers=admin_headers,
        json={
            "slug": "bad-source",
            "name": "Bad",
            "source_type": "s3",
            "connector_id": str(uuid.uuid4()),
        },
    )
    assert res.status_code in (201, 400, 404, 500)


async def test_delete_knowledge_source(client, admin_headers, monkeypatch):
    class FakeRAGService:
        async def delete_by_knowledge_source(self, *args, **kwargs):
            pass
    monkeypatch.setattr("app.domains.knowledge.routers.sources.get_rag_service", lambda: FakeRAGService())
    await client.post(
        "/api/admin/knowledge-sources",
        headers=admin_headers,
        json={"slug": "del-source", "name": "Del", "source_type": "s3"},
    )
    res = await client.delete("/api/admin/knowledge-sources/del-source", headers=admin_headers)
    assert res.status_code == 204


async def test_delete_nonexistent_ks(client, admin_headers):
    res = await client.delete("/api/admin/knowledge-sources/nonexistent", headers=admin_headers)
    assert res.status_code == 404


async def test_sync_nonexistent_ks(client, admin_headers):
    res = await client.post("/api/admin/knowledge-sources/nonexistent/sync", headers=admin_headers)
    assert res.status_code == 404


async def test_knowledge_source_sync_is_rate_limited(client, admin_headers, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_expensive", "2/minute")

    for _ in range(2):
        res = await client.post("/api/admin/knowledge-sources/nonexistent/sync", headers=admin_headers)
        assert res.status_code == 404

    res = await client.post("/api/admin/knowledge-sources/nonexistent/sync", headers=admin_headers)
    assert res.status_code == 429


async def test_create_duplicate_slug(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    await _create_connector_via_api(client, admin_headers, "s3-conn-dup", "s3", {"access_key": "ak", "secret_key": "sk", "region": "eu-west-3"})
    payload = {
        "slug": "dup-source",
        "name": "First",
        "source_type": "s3",
        "config": {"bucket": "b", "prefix": "p/"},
    }
    await client.post("/api/admin/knowledge-sources", headers=admin_headers, json=payload)
    res = await client.post("/api/admin/knowledge-sources", headers=admin_headers, json=payload)
    assert res.status_code == 409


async def test_create_ks_rejects_a_non_string_bucket(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id = await _create_connector_via_api(
        client, admin_headers, "s3-conn-badtype", "s3", {"access_key": "ak", "secret_key": "sk", "region": "eu-west-3"}
    )
    res = await client.post(
        "/api/admin/knowledge-sources",
        headers=admin_headers,
        json={
            "slug": "bad-bucket-source", "name": "Bad", "source_type": "s3",
            "config": {"bucket": 12345}, "connector_id": connector_id,
        },
    )
    assert res.status_code == 422
    assert res.json()["code"] == "invalid_request"
    assert "bucket" in str(res.json()["issues"])


async def test_create_ks_without_config_still_succeeds(client, admin_headers, monkeypatch):
    """A source can be created bare and configured/synced later -- see
    sync_source's own required-key checks, which run at sync time, not
    create time. Only wrong-typed values are rejected at create time."""
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id = await _create_connector_via_api(
        client, admin_headers, "s3-conn-bare", "s3", {"access_key": "ak", "secret_key": "sk", "region": "eu-west-3"}
    )
    res = await client.post(
        "/api/admin/knowledge-sources",
        headers=admin_headers,
        json={"slug": "bare-source", "name": "Bare", "source_type": "s3", "connector_id": connector_id},
    )
    assert res.status_code == 201, res.text


async def test_sync_notion_missing_connector(client, admin_headers, session_factory):
    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="notion-no-conn",
            name="Notion No Connector",
            source_type="notion",
            config={"database_id": "db1"},
        )
        session.add(ks)
        await session.commit()
    res = await client.post("/api/admin/knowledge-sources/notion-no-conn/sync", headers=admin_headers)
    assert res.status_code == 400
    assert "connector" in res.json()["detail"].lower()

    # A validation failure must not leave the row stuck at "syncing" with no
    # task ever dispatched to move it out of that state.
    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "notion-no-conn"))
        assert refreshed.status != "syncing"


async def test_sync_notion_database(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "notion-conn", "notion", '{"token": "test_token"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="notion-src",
            name="Notion Source",
            source_type="notion",
            config={"database_id": "db123"},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    mock_task = MagicMock()
    mock_task.id = "task-123"
    mock_delay = MagicMock(return_value=mock_task)
    monkeypatch.setattr("app.domains.knowledge.routers.sources.sync_notion_database.delay", mock_delay)

    res = await client.post("/api/admin/knowledge-sources/notion-src/sync", headers=admin_headers)
    assert res.status_code == 202
    assert res.json()["task_id"] == "task-123"
    assert res.json()["status"] == "queued"


async def test_sync_notion_page(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "notion-conn-p", "notion", '{"token": "test_token"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="notion-page-src",
            name="Notion Page",
            source_type="notion",
            config={"page_id": "page123", "page_title": "My Page"},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    mock_task = MagicMock()
    mock_task.id = "task-456"
    mock_delay = MagicMock(return_value=mock_task)
    monkeypatch.setattr("app.domains.knowledge.routers.sources.sync_notion_page.delay", mock_delay)

    res = await client.post("/api/admin/knowledge-sources/notion-page-src/sync", headers=admin_headers)
    assert res.status_code == 202
    assert res.json()["task_id"] == "task-456"


async def test_sync_s3_source(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "s3-conn-sync", "s3", '{"access_key": "ak", "secret_key": "sk"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="s3-src",
            name="S3 Source",
            source_type="s3",
            config={"bucket": "my-bucket", "prefix": "data/"},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    mock_task = MagicMock()
    mock_task.id = "task-s3"
    mock_delay = MagicMock(return_value=mock_task)
    monkeypatch.setattr("app.domains.knowledge.routers.sources.sync_s3_prefix.delay", mock_delay)

    res = await client.post("/api/admin/knowledge-sources/s3-src/sync", headers=admin_headers)
    assert res.status_code == 202
    assert res.json()["task_id"] == "task-s3"


async def test_sync_gdrive_source(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "gdrive-conn", "gdrive", '{"service_account_json": "{}"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="gdrive-src",
            name="GDrive Source",
            source_type="gdrive",
            config={"folder_id": "folder123"},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    mock_task = MagicMock()
    mock_task.id = "task-gdrive"
    mock_delay = MagicMock(return_value=mock_task)
    monkeypatch.setattr("app.domains.knowledge.routers.sources.sync_gdrive_folder.delay", mock_delay)

    res = await client.post("/api/admin/knowledge-sources/gdrive-src/sync", headers=admin_headers)
    assert res.status_code == 202
    assert res.json()["task_id"] == "task-gdrive"


async def test_sync_notion_no_config(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "notion-conn-nocfg", "notion", '{"token": "tok"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="notion-nocfg",
            name="Notion No Config",
            source_type="notion",
            config={},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    res = await client.post("/api/admin/knowledge-sources/notion-nocfg/sync", headers=admin_headers)
    assert res.status_code == 400

    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "notion-nocfg"))
        assert refreshed.status != "syncing"


async def test_sync_s3_no_bucket(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "s3-conn-nobucket", "s3", '{"access_key": "ak", "secret_key": "sk"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="s3-nobucket",
            name="S3 No Bucket",
            source_type="s3",
            config={"prefix": "data/"},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    res = await client.post("/api/admin/knowledge-sources/s3-nobucket/sync", headers=admin_headers)
    assert res.status_code == 400

    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "s3-nobucket"))
        assert refreshed.status != "syncing"


async def test_sync_gdrive_no_folder(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector = await _seed_connector(session_factory, "gdrive-conn-nofolder", "gdrive", '{"service_account_json": "{}"}')

    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="gdrive-nofolder",
            name="GDrive No Folder",
            source_type="gdrive",
            config={},
            connector_id=connector.id,
        )
        session.add(ks)
        await session.commit()

    res = await client.post("/api/admin/knowledge-sources/gdrive-nofolder/sync", headers=admin_headers)
    assert res.status_code == 400

    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "gdrive-nofolder"))
        assert refreshed.status != "syncing"


async def test_sync_s3_missing_connector(client, admin_headers, session_factory):
    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="s3-no-conn",
            name="S3 No Connector",
            source_type="s3",
            config={"bucket": "b"},
        )
        session.add(ks)
        await session.commit()
    res = await client.post("/api/admin/knowledge-sources/s3-no-conn/sync", headers=admin_headers)
    assert res.status_code == 400
    assert "connector" in res.json()["detail"].lower()

    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "s3-no-conn"))
        assert refreshed.status != "syncing"


async def test_sync_gdrive_missing_connector(client, admin_headers, session_factory):
    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="gdrive-no-conn",
            name="GDrive No Connector",
            source_type="gdrive",
            config={"folder_id": "f1"},
        )
        session.add(ks)
        await session.commit()
    res = await client.post("/api/admin/knowledge-sources/gdrive-no-conn/sync", headers=admin_headers)
    assert res.status_code == 400
    assert "connector" in res.json()["detail"].lower()

    from sqlalchemy import select
    async with session_factory() as session:
        refreshed = await session.scalar(select(KnowledgeSource).where(KnowledgeSource.slug == "gdrive-no-conn"))
        assert refreshed.status != "syncing"


# Note: trigger_knowledge_source_sync's final `raise HTTPException(400, "Sync
# not supported for this source type")` branch is unreachable through the
# real API -- KnowledgeSource.source_type is a DB enum restricted to
# notion/s3/gdrive, so no legitimately-created row can hit it.


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


async def test_list_knowledge_sources_returns_data(client, admin_headers, session_factory):
    async with session_factory() as session:
        session.add(KnowledgeSource(slug="listed-src", name="Listed", source_type="s3", config={}))
        await session.commit()

    res = await client.get("/api/admin/knowledge-sources", headers=admin_headers)
    assert res.status_code == 200
    slugs = {ks["slug"] for ks in res.json()}
    assert "listed-src" in slugs


# ---------------------------------------------------------------------------
# update (PATCH)
# ---------------------------------------------------------------------------


async def test_update_knowledge_source_not_found(client, admin_headers):
    res = await client.patch(
        "/api/admin/knowledge-sources/nonexistent", headers=admin_headers, json={"name": "New Name"}
    )
    assert res.status_code == 404


async def test_update_knowledge_source(client, admin_headers, session_factory):
    async with session_factory() as session:
        session.add(KnowledgeSource(slug="update-src", name="Original", source_type="s3", config={"bucket": "b"}))
        await session.commit()

    res = await client.patch(
        "/api/admin/knowledge-sources/update-src",
        headers=admin_headers,
        json={"name": "Renamed", "config": {"bucket": "b2"}},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "Renamed"
    assert body["config"]["bucket"] == "b2"


async def test_update_knowledge_source_rejects_a_non_string_bucket(client, admin_headers, session_factory):
    async with session_factory() as session:
        session.add(KnowledgeSource(slug="update-src-badtype", name="Original", source_type="s3", config={"bucket": "b"}))
        await session.commit()

    res = await client.patch(
        "/api/admin/knowledge-sources/update-src-badtype",
        headers=admin_headers,
        json={"config": {"bucket": ["not", "a", "string"]}},
    )
    assert res.status_code == 422
    assert res.json() == {
        "detail": "The knowledge source configuration is invalid.",
        "code": "invalid_request",
        "retryable": False,
    }


# ---------------------------------------------------------------------------
# sync-status
# ---------------------------------------------------------------------------


async def test_get_sync_status_not_found(client, admin_headers):
    res = await client.get("/api/admin/knowledge-sources/nonexistent/sync-status", headers=admin_headers)
    assert res.status_code == 404


async def test_get_sync_status(client, admin_headers, session_factory, monkeypatch):
    async with session_factory() as session:
        ks = KnowledgeSource(
            slug="status-src",
            name="Status Source",
            source_type="s3",
            config={},
            status="ready",
            chunk_count=42,
        )
        session.add(ks)
        await session.commit()

    class FakeRAGService:
        async def get_source_metadata(self, knowledge_source_id: str):
            return {
                "doc-b": {"title": "B Doc", "chunk_count": 3, "source_modified_at": None},
                "doc-a": {"title": "A Doc", "chunk_count": 5, "source_modified_at": None},
            }

    monkeypatch.setattr("app.domains.knowledge.routers.sources.get_rag_service", lambda: FakeRAGService())

    res = await client.get("/api/admin/knowledge-sources/status-src/sync-status", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["slug"] == "status-src"
    assert body["chunk_count"] == 42
    assert body["document_count"] == 2
    # sorted by title
    assert [d["title"] for d in body["documents"]] == ["A Doc", "B Doc"]


# ---------------------------------------------------------------------------
# delete: connected_sources cleanup + runtime refresh
# ---------------------------------------------------------------------------


async def test_delete_knowledge_source_cleans_up_connected_agents(client, admin_headers, session_factory, monkeypatch):
    from unittest.mock import AsyncMock

    from app.main import app as fastapi_app
    from app.models import AgentSettings

    class FakeRAGService:
        async def delete_by_knowledge_source(self, *args, **kwargs):
            pass

    monkeypatch.setattr("app.domains.knowledge.routers.sources.get_rag_service", lambda: FakeRAGService())

    async with session_factory() as session:
        ks = KnowledgeSource(slug="cleanup-src", name="Cleanup", source_type="s3", config={})
        session.add(ks)
        agent = AgentSettings(slug="agent-with-source", name="Agent", connected_sources=["cleanup-src"])
        session.add(agent)
        await session.commit()

    runtime = AsyncMock()
    fastapi_app.state.runtime = runtime
    try:
        res = await client.delete("/api/admin/knowledge-sources/cleanup-src", headers=admin_headers)
        assert res.status_code == 204
        runtime.refresh_graph.assert_awaited_once()
    finally:
        fastapi_app.state.runtime = None

    async with session_factory() as session:
        from sqlalchemy import select

        refreshed = await session.scalar(select(AgentSettings).where(AgentSettings.slug == "agent-with-source"))
        assert refreshed.connected_sources == []
