"""Tests for the connector-browse API (app/domains/connectors/routers/browse.py).

Notion, S3, and Google Drive clients are always mocked here -- this router
exists purely to proxy third-party browse calls, so hitting the real
services would require live credentials and would be exactly the kind of
external API traffic we want tests to never generate.
"""

import httpx
import pytest
from notion_client.errors import APIResponseError

from app.domains.connectors.routers import browse
from app.models import Connector

pytestmark = pytest.mark.asyncio


async def _seed_connector(session_factory, slug="conn", connector_type="notion"):
    async with session_factory() as s:
        conn = Connector(slug=slug, name=slug, connector_type=connector_type)
        s.add(conn)
        await s.commit()
        await s.refresh(conn)
        return conn


def _api_error(code: str, status: int = 400) -> APIResponseError:
    return APIResponseError(code=code, status=status, message="err", headers=httpx.Headers({}), raw_body_text="{}")


@pytest.fixture(autouse=True)
def _fake_credentials(monkeypatch):
    """Every browse endpoint calls get_connector_credentials(_encrypted) before
    building a client -- stub it so tests never need real Fernet-encrypted secrets."""
    monkeypatch.setattr(browse, "get_connector_credentials", lambda conn: {"token": "fake-token"})
    monkeypatch.setattr(browse, "get_connector_credentials_encrypted", lambda conn: "encrypted-blob")


# ---------------------------------------------------------------------------
# Fake Notion client
# ---------------------------------------------------------------------------


class _FakeDatabases:
    def __init__(self, retrieve_result=None, retrieve_raises=False, query_pages=None):
        self._retrieve_result = retrieve_result
        self._retrieve_raises = retrieve_raises
        self._query_pages = query_pages or []

    def retrieve(self, _database_id):
        if self._retrieve_raises:
            raise RuntimeError("retrieve failed")
        return self._retrieve_result

    def query(self, database_id=None, start_cursor=None, page_size=100):
        return self._query_pages.pop(0)


class _FakePages:
    def __init__(self, retrieve_result=None, retrieve_raises=False):
        self._retrieve_result = retrieve_result
        self._retrieve_raises = retrieve_raises

    def retrieve(self, page_id):
        if self._retrieve_raises:
            raise RuntimeError("retrieve failed")
        return self._retrieve_result


class _FakeBlockChildren:
    def __init__(self, pages):
        self._pages = pages

    def list(self, page_id, start_cursor=None, page_size=100):
        return self._pages.pop(0)


class _FakeBlocks:
    def __init__(self, pages):
        self.children = _FakeBlockChildren(pages)


class FakeNotionClient:
    def __init__(
        self,
        search_pages=None,
        search_raises=None,
        databases: _FakeDatabases | None = None,
        pages: _FakePages | None = None,
        blocks: _FakeBlocks | None = None,
    ):
        self._search_pages = search_pages or []
        self._search_raises = search_raises
        self.databases = databases or _FakeDatabases()
        self.pages = pages or _FakePages()
        self.blocks = blocks or _FakeBlocks([])

    def search(self, start_cursor=None, page_size=100):
        if self._search_raises:
            raise self._search_raises
        return self._search_pages.pop(0)


def _patch_notion_client(monkeypatch, fake_client):
    monkeypatch.setattr(browse, "Client", lambda auth: fake_client)


# ---------------------------------------------------------------------------
# shared 404 / 400 behavior (only needs to be proven once per family)
# ---------------------------------------------------------------------------


async def test_list_notion_databases_connector_not_found(client, admin_headers):
    res = await client.get("/api/admin/connectors/nope/browse/notion/databases", headers=admin_headers)
    assert res.status_code == 404


async def test_list_notion_databases_wrong_connector_type(client, admin_headers, session_factory):
    await _seed_connector(session_factory, slug="s3conn", connector_type="s3")
    res = await client.get("/api/admin/connectors/s3conn/browse/notion/databases", headers=admin_headers)
    assert res.status_code == 400


async def test_notion_endpoints_admin_only(client, auth_headers):
    res = await client.get("/api/admin/connectors/x/browse/notion/databases", headers=auth_headers)
    assert res.status_code == 403


# ---------------------------------------------------------------------------
# list_notion_databases
# ---------------------------------------------------------------------------


async def test_list_notion_databases_success_with_pagination(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        search_pages=[
            {"results": [{"object": "database", "id": "db1", "url": "https://n/db1"}], "next_cursor": "c2"},
            {"results": [{"object": "page", "id": "pg1"}], "next_cursor": None},
        ],
        databases=_FakeDatabases(retrieve_result={"title": [{"plain_text": "My "}, {"plain_text": "DB"}]}),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/databases", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0] == {"id": "db1", "name": "My DB", "type": "database", "url": "https://n/db1"}


async def test_list_notion_databases_retrieve_failure_falls_back_to_search_title(
    client, admin_headers, session_factory, monkeypatch
):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        search_pages=[
            {
                "results": [{"object": "database", "id": "db1", "title": [{"plain_text": "Fallback"}]}],
                "next_cursor": None,
            }
        ],
        databases=_FakeDatabases(retrieve_raises=True),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/databases", headers=admin_headers)
    assert res.status_code == 200
    assert res.json()[0]["name"] == "Fallback"


async def test_list_notion_databases_untitled_when_no_title(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        search_pages=[{"results": [{"object": "database", "id": "db1"}], "next_cursor": None}],
        databases=_FakeDatabases(retrieve_result={"title": []}),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/databases", headers=admin_headers)
    assert res.json()[0]["name"] == "Untitled"


@pytest.mark.parametrize(
    "code,expected_status",
    [("unauthorized", 401), ("restricted_resource", 403), ("something_else", 502)],
)
async def test_list_notion_databases_api_errors(
    client, admin_headers, session_factory, monkeypatch, code, expected_status
):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(search_raises=_api_error(code))
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/databases", headers=admin_headers)
    assert res.status_code == expected_status


async def test_list_notion_databases_missing_token_400(client, admin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(browse, "get_connector_credentials", lambda conn: {})
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    res = await client.get("/api/admin/connectors/notion1/browse/notion/databases", headers=admin_headers)
    assert res.status_code == 400


# ---------------------------------------------------------------------------
# list_notion_database_pages
# ---------------------------------------------------------------------------


async def test_list_notion_database_pages_extracts_title_property(
    client, admin_headers, session_factory, monkeypatch
):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        databases=_FakeDatabases(
            query_pages=[
                {
                    "results": [
                        {
                            "id": "pg1",
                            "url": "https://n/pg1",
                            "properties": {"Name": {"title": [{"plain_text": "Row "}, {"plain_text": "One"}]}},
                        }
                    ],
                    "next_cursor": None,
                }
            ]
        ),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get(
        "/api/admin/connectors/notion1/browse/notion/databases/db1/pages", headers=admin_headers
    )
    assert res.status_code == 200
    assert res.json()[0]["name"] == "Row One"


async def test_list_notion_database_pages_untitled_fallback(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        databases=_FakeDatabases(query_pages=[{"results": [{"id": "pg1", "properties": {}}], "next_cursor": None}])
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get(
        "/api/admin/connectors/notion1/browse/notion/databases/db1/pages", headers=admin_headers
    )
    assert res.json()[0]["name"] == "Untitled"


# ---------------------------------------------------------------------------
# list_notion_pages
# ---------------------------------------------------------------------------


async def test_list_notion_pages_filters_and_caps_results(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    results = (
        [{"object": "database", "id": "not-a-page"}]
        + [{"object": "page", "id": f"p{i}", "parent": {"type": "database"}} for i in range(2)]
        + [{"object": "page", "id": f"wp{i}", "parent": {"type": "workspace"}} for i in range(25)]
    )
    fake = FakeNotionClient(
        search_pages=[{"results": results, "next_cursor": None}],
        pages=_FakePages(retrieve_result={"properties": {"title": {"title": [{"plain_text": "Page"}]}}}),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/pages", headers=admin_headers)
    assert res.status_code == 200
    assert len(res.json()) == 20  # capped at max_results


async def test_list_notion_pages_retrieve_failure_falls_back_to_untitled(
    client, admin_headers, session_factory, monkeypatch
):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        search_pages=[
            {"results": [{"object": "page", "id": "p1", "parent": {"type": "workspace"}}], "next_cursor": None}
        ],
        pages=_FakePages(retrieve_raises=True),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/pages", headers=admin_headers)
    assert res.json()[0]["name"] == "Untitled"


# ---------------------------------------------------------------------------
# list_notion_page_children
# ---------------------------------------------------------------------------


async def test_list_notion_page_children_only_child_pages(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        blocks=_FakeBlocks(
            [
                {
                    "results": [
                        {"id": "b1", "type": "child_page", "child_page": {"title": "Child A"}},
                        {"id": "b2", "type": "paragraph"},
                    ],
                    "next_cursor": None,
                }
            ]
        )
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get(
        "/api/admin/connectors/notion1/browse/notion/pages/pg1/children", headers=admin_headers
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0]["name"] == "Child A"


# ---------------------------------------------------------------------------
# debug_notion_search
# ---------------------------------------------------------------------------


async def test_debug_notion_search(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    fake = FakeNotionClient(
        search_pages=[
            {
                "has_more": False,
                "next_cursor": None,
                "results": [{"object": "database", "id": "db1", "title": [{"plain_text": "T"}]}],
            }
        ],
        databases=_FakeDatabases(retrieve_result={"title": [{"plain_text": "T"}]}),
    )
    _patch_notion_client(monkeypatch, fake)

    res = await client.get("/api/admin/connectors/notion1/browse/notion/debug", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["results"][0]["object"] == "database"


# ---------------------------------------------------------------------------
# S3 buckets
# ---------------------------------------------------------------------------


async def test_list_s3_buckets_connector_not_found(client, admin_headers):
    res = await client.get("/api/admin/connectors/nope/browse/s3/buckets", headers=admin_headers)
    assert res.status_code == 404


async def test_list_s3_buckets_wrong_connector_type(client, admin_headers, session_factory):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    res = await client.get("/api/admin/connectors/notion1/browse/s3/buckets", headers=admin_headers)
    assert res.status_code == 400


async def test_list_s3_buckets_success(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="s3conn", connector_type="s3")

    class FakeS3Client:
        def list_buckets(self):
            return {"Buckets": [{"Name": "bucket-a", "CreationDate": "2026-01-01T00:00:00Z"}]}

    monkeypatch.setattr(browse, "_get_s3_client", lambda creds: FakeS3Client())

    res = await client.get("/api/admin/connectors/s3conn/browse/s3/buckets", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == [{"name": "bucket-a", "created_at": "2026-01-01T00:00:00Z"}]


async def test_list_s3_buckets_error_returns_502(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="s3conn", connector_type="s3")

    def boom(creds):
        raise RuntimeError("network down")

    monkeypatch.setattr(browse, "_get_s3_client", boom)

    res = await client.get("/api/admin/connectors/s3conn/browse/s3/buckets", headers=admin_headers)
    assert res.status_code == 502


# ---------------------------------------------------------------------------
# Google Drive
# ---------------------------------------------------------------------------


class _FakeFilesList:
    def __init__(self, pages):
        self._pages = pages

    def execute(self):
        return self._pages.pop(0)


class _FakeFiles:
    def __init__(self, pages):
        self._pages = pages

    def list(self, **kwargs):
        return _FakeFilesList(self._pages)


class FakeGDriveService:
    def __init__(self, pages):
        self._files = _FakeFiles(pages)

    def files(self):
        return self._files


async def test_gdrive_root_connector_not_found(client, admin_headers):
    res = await client.get("/api/admin/connectors/nope/browse/gdrive/folders", headers=admin_headers)
    assert res.status_code == 404


async def test_gdrive_root_wrong_connector_type(client, admin_headers, session_factory):
    await _seed_connector(session_factory, slug="notion1", connector_type="notion")
    res = await client.get("/api/admin/connectors/notion1/browse/gdrive/folders", headers=admin_headers)
    assert res.status_code == 400


async def test_gdrive_root_success_with_pagination(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="gdrive1", connector_type="gdrive")
    fake_service = FakeGDriveService(
        [
            {
                "files": [{"id": "f1", "name": "Folder A", "mimeType": "application/vnd.google-apps.folder"}],
                "nextPageToken": "tok2",
            },
            {"files": [{"id": "f2", "name": "doc.pdf", "mimeType": "application/pdf", "webViewLink": "https://x"}]},
        ]
    )
    monkeypatch.setattr(browse, "_get_gdrive_service", lambda conn: fake_service)

    res = await client.get("/api/admin/connectors/gdrive1/browse/gdrive/folders", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 2
    assert body[0]["type"] == "folder"
    assert body[1]["type"] == "file"
    assert body[1]["url"] == "https://x"


async def test_gdrive_children_success(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="gdrive1", connector_type="gdrive")
    fake_service = FakeGDriveService([{"files": [{"id": "f1", "name": "Sub", "mimeType": "application/pdf"}]}])
    monkeypatch.setattr(browse, "_get_gdrive_service", lambda conn: fake_service)

    res = await client.get(
        "/api/admin/connectors/gdrive1/browse/gdrive/folders/parent1/children", headers=admin_headers
    )
    assert res.status_code == 200
    assert res.json()[0]["name"] == "Sub"


async def test_gdrive_error_returns_502(client, admin_headers, session_factory, monkeypatch):
    await _seed_connector(session_factory, slug="gdrive1", connector_type="gdrive")

    def boom(conn):
        raise RuntimeError("gdrive down")

    monkeypatch.setattr(browse, "_get_gdrive_service", boom)

    res = await client.get("/api/admin/connectors/gdrive1/browse/gdrive/folders", headers=admin_headers)
    assert res.status_code == 502
