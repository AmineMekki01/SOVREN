"""Tests for Jira service – mocked HTTP to avoid external calls."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.integrations.jira import JiraService, adf_to_text, get_jira_service_from_connector

pytestmark = pytest.mark.asyncio


async def test_jira_request_uses_an_explicit_timeout_not_httpxs_5s_default():
    """httpx's own default (5s connect/read/write/pool) is too tight for Jira
    Cloud and turns a slow-but-successful response into a spurious failure."""
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = "{}"
    mock_resp.json.return_value = {}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        await svc._request("GET", "/issue/PROJ-1")

        _, kwargs = mock_client_cls.call_args
        timeout = kwargs.get("timeout")
        assert timeout is not None
        assert timeout != httpx.Timeout(timeout=5.0)


async def test_jira_request_success():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"key": "PROJ-1"}'
    mock_resp.json.return_value = {"key": "PROJ-1"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc._request("GET", "/issue/PROJ-1")
        assert result == {"key": "PROJ-1"}


async def test_jira_request_error():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 404
    mock_resp.text = "Not Found"

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        with pytest.raises(ValueError, match="Jira API error"):
            await svc._request("GET", "/issue/MISSING")


async def test_jira_request_empty_response():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 204
    mock_resp.text = ""

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc._request("DELETE", "/issue/PROJ-1")
        assert result == {}


async def test_jira_create_issue_no_project_key():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    with pytest.raises(ValueError, match="project_key is required"):
        await svc.create_issue("summary", "description")


async def test_jira_create_issue_success():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token", project_key="PROJ")

    createmeta_resp = MagicMock()
    createmeta_resp.status_code = 200
    createmeta_resp.text = '{"projects": [{"issuetypes": [{"name": "Task"}]}]}'
    createmeta_resp.json.return_value = {
        "projects": [{"issuetypes": [{"name": "Task"}]}]
    }

    create_resp = MagicMock()
    create_resp.status_code = 201
    create_resp.text = '{"id": "10001", "key": "PROJ-1", "self": "https://test.atlassian.net/rest/api/3/issue/10001"}'
    create_resp.json.return_value = {"id": "10001", "key": "PROJ-1"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(side_effect=[createmeta_resp, create_resp])

        result = await svc.create_issue("Test summary", "Test description")
        assert result["key"] == "PROJ-1"
        assert result["id"] == "10001"


async def test_jira_create_issue_success_logs_nothing_at_warning(caplog):
    """The issue-types probe and the create payload (which includes the
    user/agent-composed description text) used to log at WARNING on every
    successful call -- a severity typically wired to alerting/log
    monitoring, risking incidental PII exposure and drowning out genuine
    warnings from this integration."""
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token", project_key="PROJ")

    createmeta_resp = MagicMock()
    createmeta_resp.status_code = 200
    createmeta_resp.text = '{"projects": [{"issuetypes": [{"name": "Task"}]}]}'
    createmeta_resp.json.return_value = {
        "projects": [{"issuetypes": [{"name": "Task"}]}]
    }

    create_resp = MagicMock()
    create_resp.status_code = 201
    create_resp.text = '{"id": "10001", "key": "PROJ-1", "self": "https://test.atlassian.net/rest/api/3/issue/10001"}'
    create_resp.json.return_value = {"id": "10001", "key": "PROJ-1"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(side_effect=[createmeta_resp, create_resp])

        with caplog.at_level("WARNING", logger="app.integrations.jira"):
            await svc.create_issue("Test summary", "Sensitive description with user PII")

    warning_records = [r for r in caplog.records if r.levelname == "WARNING"]
    assert warning_records == []


async def test_jira_create_issue_with_reporter():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token", project_key="PROJ")

    createmeta_resp = MagicMock()
    createmeta_resp.status_code = 200
    createmeta_resp.text = '{"projects": [{"issuetypes": [{"name": "Task"}]}]}'
    createmeta_resp.json.return_value = {
        "projects": [{"issuetypes": [{"name": "Task"}]}]
    }

    user_search_resp = MagicMock()
    user_search_resp.status_code = 200
    user_search_resp.text = '[{"accountId": "acc-9", "emailAddress": "reporter@test.com"}]'
    user_search_resp.json.return_value = [{"accountId": "acc-9", "emailAddress": "reporter@test.com"}]

    create_resp = MagicMock()
    create_resp.status_code = 201
    create_resp.text = '{"id": "10002", "key": "PROJ-2"}'
    create_resp.json.return_value = {"id": "10002", "key": "PROJ-2"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(side_effect=[createmeta_resp, user_search_resp, create_resp])

        result = await svc.create_issue(
            "Bug report", "Something broke", reporter_email="reporter@test.com"
        )
        assert result["key"] == "PROJ-2"

        create_call = mock_client.request.call_args_list[-1]
        payload = create_call.kwargs["json"]
        assert payload["fields"]["reporter"] == {"id": "acc-9"}


async def test_jira_create_issue_reporter_not_found_leaves_unattributed():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token", project_key="PROJ")

    createmeta_resp = MagicMock()
    createmeta_resp.status_code = 200
    createmeta_resp.text = '{"projects": [{"issuetypes": [{"name": "Task"}]}]}'
    createmeta_resp.json.return_value = {"projects": [{"issuetypes": [{"name": "Task"}]}]}

    user_search_resp = MagicMock()
    user_search_resp.status_code = 200
    user_search_resp.text = "[]"
    user_search_resp.json.return_value = []

    create_resp = MagicMock()
    create_resp.status_code = 201
    create_resp.text = '{"id": "10003", "key": "PROJ-3"}'
    create_resp.json.return_value = {"id": "10003", "key": "PROJ-3"}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(side_effect=[createmeta_resp, user_search_resp, create_resp])

        result = await svc.create_issue(
            "Bug report", "Something broke", reporter_email="nobody@test.com"
        )
        assert result["key"] == "PROJ-3"

        create_call = mock_client.request.call_args_list[-1]
        payload = create_call.kwargs["json"]
        assert "reporter" not in payload["fields"]


async def test_jira_get_issue():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"key": "PROJ-1", "fields": {"summary": "Test"}}'
    mock_resp.json.return_value = {"key": "PROJ-1", "fields": {"summary": "Test"}}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.get_issue("PROJ-1")
        assert result["key"] == "PROJ-1"


async def test_jira_search_issues():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"issues": [{"key": "PROJ-1"}, {"key": "PROJ-2"}]}'
    mock_resp.json.return_value = {"issues": [{"key": "PROJ-1"}, {"key": "PROJ-2"}]}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.search_issues('reporter = "user@test.com"')
        assert [i["key"] for i in result] == ["PROJ-1", "PROJ-2"]

        call = mock_client.request.call_args
        assert call.args[0] == "POST"
        assert call.args[1] == "https://test.atlassian.net/rest/api/3/search/jql"
        assert call.kwargs["json"]["jql"] == 'reporter = "user@test.com"'


async def test_jira_search_issues_empty():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"issues": []}'
    mock_resp.json.return_value = {"issues": []}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.search_issues('reporter = "nobody@test.com"')
        assert result == []


async def test_jira_find_account_id_matches_email():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '[{"accountId": "acc-1", "emailAddress": "reporter@test.com"}]'
    mock_resp.json.return_value = [{"accountId": "acc-1", "emailAddress": "reporter@test.com"}]

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.find_account_id("reporter@test.com")
        assert result == "acc-1"


async def test_jira_find_account_id_no_match():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = "[]"
    mock_resp.json.return_value = []

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.find_account_id("nobody@test.com")
        assert result is None


async def test_jira_get_comments():
    svc = JiraService("https://test.atlassian.net", "user@test.com", "token")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"comments": [{"author": {"displayName": "Alice"}}]}'
    mock_resp.json.return_value = {"comments": [{"author": {"displayName": "Alice"}}]}

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.request = AsyncMock(return_value=mock_resp)

        result = await svc.get_comments("PROJ-1")
        assert result[0]["author"]["displayName"] == "Alice"


def test_adf_to_text_paragraph():
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Hello world"}]},
        ],
    }
    assert adf_to_text(doc).strip() == "Hello world"


def test_adf_to_text_empty():
    assert adf_to_text(None) == ""
    assert adf_to_text({}) == ""


def test_adf_to_text_mention_resolves_to_name_not_empty_string():
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Hey "},
                    {"type": "mention", "attrs": {"id": "abc123", "text": "@John Doe"}},
                    {"type": "text", "text": " can you take this?"},
                ],
            },
        ],
    }
    result = adf_to_text(doc)
    assert "@John Doe" in result
    assert result.index("Hey") < result.index("@John Doe") < result.index("can you take this?")


def test_adf_to_text_mention_falls_back_to_id_when_text_attr_missing():
    node = {"type": "mention", "attrs": {"id": "abc123"}}
    assert adf_to_text(node) == "@abc123"


def test_adf_to_text_code_block_is_fenced_and_separated_from_surrounding_text():
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Before:"}]},
            {
                "type": "codeBlock",
                "attrs": {"language": "python"},
                "content": [{"type": "text", "text": "def f():\n    return 1"}],
            },
            {"type": "paragraph", "content": [{"type": "text", "text": "After."}]},
        ],
    }
    result = adf_to_text(doc)
    assert "```python\ndef f():\n    return 1\n```" in result
    assert "return 1 After." not in result


def test_adf_to_text_bullet_list_gets_markers_and_stays_separated():
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "bulletList",
                "content": [
                    {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "First"}]}]},
                    {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Second"}]}]},
                ],
            },
            {"type": "paragraph", "content": [{"type": "text", "text": "After the list."}]},
        ],
    }
    result = adf_to_text(doc)

    assert "- First" in result
    assert "- Second" in result
    assert "After the list." in result


def test_adf_to_text_ordered_list_numbers_items():
    doc = {
        "type": "orderedList",
        "content": [
            {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "One"}]}]},
            {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Two"}]}]},
        ],
    }
    result = adf_to_text(doc)
    assert "1. One" in result
    assert "2. Two" in result


async def test_get_jira_service_from_connector():
    from cryptography.fernet import Fernet
    from app.core.config import settings
    from app.models import Connector, Secret
    from app.domains.connectors.service import encrypt_credentials

    old_key = settings.fernet_key
    settings.fernet_key = Fernet.generate_key().decode()
    try:
        creds = {"base_url": "https://test.atlassian.net", "email": "u@t.com", "api_token": "tok"}
        secret = Secret(
            slug="jira-secret",
            name="Jira Secret",
            secret_type="jira",
            credentials_encrypted=encrypt_credentials(creds),
        )
        connector = Connector(
            slug="jira-conn",
            name="Jira",
            connector_type="jira",
            secret=secret,
            config={"project_key": "PROJ"},
        )

        svc = await get_jira_service_from_connector(connector)
        assert svc.base_url == "https://test.atlassian.net"
        assert svc.email == "u@t.com"
        assert svc.api_token == "tok"
        assert svc.project_key == "PROJ"
    finally:
        settings.fernet_key = old_key


async def test_get_first_jira_connector_none(session_factory, monkeypatch):
    from app.db import session as db_session
    from app.integrations.jira import get_first_jira_connector

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    result = await get_first_jira_connector()
    assert result is None


async def test_get_first_jira_connector_returns_none_without_tenant_context(session_factory, monkeypatch):
    """Pins the fix's fail-closed behavior: no tenant in context means no
    connector is ever returned, rather than falling back to an unscoped
    cross-tenant query."""
    import uuid
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.integrations.jira import get_first_jira_connector
    from app.models import Connector, Secret, Tenant

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tid, slug="jira-notenant", name="Jira No Tenant"))
        await session.flush()
        secret = Secret(
            tenant_id=tid, slug="jira-secret-nt", name="Jira Secret",
            secret_type="jira", credentials_encrypted="x",
        )
        session.add(secret)
        await session.flush()
        session.add(Connector(
            tenant_id=tid, slug="jira-conn-nt", name="Jira", connector_type="jira", secret_id=secret.id,
        ))
        await session.commit()

    no_tenant_token = set_current_tenant(None)
    try:
        assert await get_first_jira_connector() is None
    finally:
        reset_current_tenant(no_tenant_token)


async def test_get_first_jira_connector_is_scoped_to_current_tenant(session_factory, monkeypatch):
    """The actual regression: previously this query had no tenant filter at
    all, so tenant B's chat agent could pick up tenant A's Jira connector
    (and its credentials) just because it happened to sort first."""
    import uuid
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.integrations.jira import get_first_jira_connector
    from app.models import Connector, Secret, Tenant

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid_a, tid_b = uuid.uuid4(), uuid.uuid4()
    async with session_factory() as session:
        session.add_all([
            Tenant(id=tid_a, slug="jira-tenant-a", name="Jira Tenant A"),
            Tenant(id=tid_b, slug="jira-tenant-b", name="Jira Tenant B"),
        ])
        await session.flush()

        secret_a = Secret(
            tenant_id=tid_a, slug="jira-secret-a", name="Jira Secret A",
            secret_type="jira", credentials_encrypted="a",
        )
        secret_b = Secret(
            tenant_id=tid_b, slug="jira-secret-b", name="Jira Secret B",
            secret_type="jira", credentials_encrypted="b",
        )
        session.add_all([secret_a, secret_b])
        await session.flush()

        session.add_all([
            Connector(
                tenant_id=tid_a, slug="jira-conn-a", name="Jira A",
                connector_type="jira", secret_id=secret_a.id, config={"project_key": "PROJA"},
            ),
            Connector(
                tenant_id=tid_b, slug="jira-conn-b", name="Jira B",
                connector_type="jira", secret_id=secret_b.id, config={"project_key": "PROJB"},
            ),
        ])
        await session.commit()

    token_a = set_current_tenant(tid_a)
    try:
        connector = await get_first_jira_connector()
    finally:
        reset_current_tenant(token_a)
    assert connector is not None
    assert connector.tenant_id == tid_a
    assert connector.config["project_key"] == "PROJA"

    token_b = set_current_tenant(tid_b)
    try:
        connector = await get_first_jira_connector()
    finally:
        reset_current_tenant(token_b)
    assert connector is not None
    assert connector.tenant_id == tid_b
    assert connector.config["project_key"] == "PROJB"
