"""Jira Service Desk integration for creating tickets from chat."""

import logging
from typing import Any

import httpx

from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.models import Connector
from app.domains.connectors.services.credentials import get_connector_credentials
from sqlalchemy import select

logger = logging.getLogger(__name__)

_JIRA_REQUEST_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0)


class JiraService:
    """
    Jira service for creating tickets via REST API.
    
    This service handles the creation of Jira issues/tickets using the Jira REST API.
    It provides methods to create issues with specified summaries, descriptions, and other attributes.
    """
    
    def __init__(self, base_url: str, email: str, api_token: str, project_key: str | None = None):
        """
        Initialize the Jira service.
        
        Args:
            base_url: Jira base URL
            email: Jira account email
            api_token: Jira API
            project_key: Optional default project key
        """
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.api_token = api_token
        self.project_key = project_key
        self._auth = (email, api_token)

    async def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        """
        Make a request to the Jira API.
        
        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            path: API endpoint path
            **kwargs: Additional arguments to pass to the request
            
        Returns:
            Response data as a dictionary
        """
        url = f"{self.base_url}/rest/api/3{path}"
        async with httpx.AsyncClient(timeout=_JIRA_REQUEST_TIMEOUT) as client:
            resp = await client.request(
                method, url, auth=self._auth, headers={"Content-Type": "application/json"}, **kwargs
            )
            if resp.status_code >= 400:
                err_detail = resp.text[:1000]
                logger.error("Jira API error: %s %s -> %d: %s", method, path, resp.status_code, err_detail)
                raise ValueError(f"Jira API error ({resp.status_code}): {err_detail}")
            return resp.json() if resp.text else {}

    async def create_issue(
        self,
        summary: str,
        description: str,
        project_key: str | None = None,
        issue_type: str = "Task",
        reporter_email: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a Jira issue.
        
        Args:
            summary: Issue summary/title
            description: Issue description
            project_key: Project key (overrides default if provided)
            issue_type: Issue type name (default: "Task")
            reporter_email: Reporter email (uses configured email if not provided)
            
        Returns:
            Created issue with at least 'id', 'key', 'self' URL
        """
        pk = project_key or self.project_key
        if not pk:
            raise ValueError("project_key is required")

        try:
            meta = await self._request("GET", "/issue/createmeta", params={"projectKeys": pk})
            projects = meta.get("projects", [])
            if not projects:
                raise ValueError(f"Project '{pk}' not found or no create permission")

            available_types: dict[str, dict] = {}
            for it in projects[0].get("issuetypes", []):
                raw_name = it.get("name", "")
                clean = raw_name.lower().replace("[system]", "").strip()
                available_types[clean] = it
            logger.debug("Project %s issue types: %s", pk, list(available_types.keys()))
        except ValueError:
            raise
        except Exception as exc:
            logger.warning("Could not validate project %s: %s", pk, exc)
            available_types = {}

        it_name = issue_type
        clean_key = issue_type.lower().replace("[system]", "").strip()
        if clean_key in available_types:
            it_name = available_types[clean_key].get("name", issue_type)

        payload = {
            "fields": {
                "project": {"key": pk},
                "summary": summary,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {"type": "paragraph", "content": [{"type": "text", "text": description}]}
                    ],
                },
                "issuetype": {"name": it_name},
            }
        }
        if reporter_email:
            account_id = await self.find_account_id(reporter_email)
            if account_id:
                payload["fields"]["reporter"] = {"id": account_id}
            else:
                logger.warning("No Jira account found for reporter email %s; issue will be unattributed", reporter_email)

        logger.debug(
            "Jira create issue project=%s issue_type=%s fields=%s",
            pk, it_name, sorted(payload["fields"].keys()),
        )
        data = await self._request("POST", "/issue", json=payload)
        logger.info("Created Jira issue %s in project %s", data.get("key"), pk)
        return data

    async def get_issue(self, issue_key: str) -> dict[str, Any]:
        """Fetch an existing Jira issue."""
        return await self._request("GET", f"/issue/{issue_key}")

    async def search_issues(self, jql: str, max_results: int = 20) -> list[dict[str, Any]]:
        """Search issues via JQL, returning the raw issue list.

        Uses /search/jql — Atlassian removed the old /search endpoint (410 Gone).
        """
        data = await self._request(
            "POST",
            "/search/jql",
            json={"jql": jql, "maxResults": max_results, "fields": ["summary", "status", "updated"]},
        )
        logger.info(
            "Jira search_issues jql_len=%d raw_response_keys=%s",
            len(jql), list(data.keys()),
        )
        return data.get("issues", [])

    async def get_comments(self, issue_key: str) -> list[dict[str, Any]]:
        """Fetch comments for an issue, oldest first."""
        data = await self._request("GET", f"/issue/{issue_key}/comment")
        return data.get("comments", [])

    async def get_current_user(self) -> dict[str, Any]:
        """Fetch the authenticated user's own profile -- the cheapest
        possible authenticated call, used to verify credentials actually
        work rather than just that the required fields are present."""
        return await self._request("GET", "/myself")

    async def find_account_id(self, email: str) -> str | None:
        """Resolve a Jira accountId from an email address.

        JQL `reporter = "<email>"` silently matches nothing on most Jira Cloud
        sites because of privacy settings, even when the email is correct —
        searching must go through accountId instead.
        """
        users = await self._request("GET", "/user/search", params={"query": email})
        if not isinstance(users, list) or not users:
            return None
        for user in users:
            if (user.get("emailAddress") or "").lower() == email.lower():
                return user.get("accountId")
        return users[0].get("accountId")


def adf_to_text(node: dict[str, Any] | None) -> str:
    """Flatten an Atlassian Document Format node into plain text."""
    if not node:
        return ""
    node_type = node.get("type")

    if node_type == "text":
        return node.get("text", "")

    if node_type == "mention":
        attrs = node.get("attrs") or {}
        return attrs.get("text") or (f"@{attrs['id']}" if attrs.get("id") else "")

    if node_type == "codeBlock":
        code = "".join(adf_to_text(child) for child in node.get("content", []))
        language = (node.get("attrs") or {}).get("language", "")
        return f"\n```{language}\n{code}\n```\n"

    if node_type in ("bulletList", "orderedList"):
        lines = []
        for i, item in enumerate(node.get("content", []), start=1):
            marker = f"{i}." if node_type == "orderedList" else "-"
            lines.append(f"{marker} {adf_to_text(item).strip()}")
        return "\n" + "\n".join(lines) + "\n"

    parts = [adf_to_text(child) for child in node.get("content", [])]
    text = " ".join(p for p in parts if p)
    if node_type in ("paragraph", "heading"):
        text += "\n"
    return text


async def get_jira_service_from_connector(connector: Connector) -> JiraService:
    """
    Build a JiraService from a stored Connector row.

    Args:
        connector: Connector row from the database

    Returns:
        JiraService instance
    """
    creds = get_connector_credentials(connector)
    config = connector.config or {}
    return JiraService(
        base_url=creds["base_url"],
        email=creds["email"],
        api_token=creds["api_token"],
        project_key=config.get("project_key"),
    )


async def get_first_jira_connector() -> Connector | None:
    """
    Return the current tenant's first Jira connector, if any.

    Scoped to whatever tenant is in context (see get_current_tenant) --
    without this, a raw unscoped query returns whichever Jira connector
    happens to sort first across ALL tenants, letting one tenant's agent
    create or read tickets through another tenant's Jira credentials.

    Returns:
        First Jira connector for the current tenant, or None if not found
        or no tenant is in context.
    """
    tenant_id = get_current_tenant()
    if tenant_id is None:
        return None
    async with tenant_scoped_session() as session:
        result = await session.scalars(
            select(Connector).where(
                Connector.connector_type == "jira",
                Connector.tenant_id == tenant_id,
            ).limit(1)
        )
        return result.first()
