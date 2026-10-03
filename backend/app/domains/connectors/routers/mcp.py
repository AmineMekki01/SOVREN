"""Admin endpoints for MCP connectors: remote tool discovery and import.

Only tools an admin explicitly selects and acknowledges can enter the tool
catalog. Remote descriptions, annotations, and schemas are untrusted; they are
guarded and bounded in ``domains/connectors/mcp.py`` before being shown or
stored.
"""

import hashlib
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AIAdminUser, DbSession
from app.core.tenant_context import get_current_tenant
from app.domains.agents.tools.mcp import MCP_TOOL_HANDLER
from app.domains.connectors.services import mcp as mcp_service
from app.domains.usage.services.audit import record_audit
from app.models import Connector, ToolDefinition

router = APIRouter(prefix="/admin/connectors", tags=["admin"])

_MCP_ERROR_STATUS = {
    "invalid_endpoint": 422,
    "invalid_credentials": 422,
    "disabled": 409,
    "timeout": 504,
}

# Provider function-name limits are 64 characters; the slug must fit inside
# them once dashes become underscores.
_MAX_TOOL_SLUG_LENGTH = 64
_MAX_CONNECTOR_SLUG_PREFIX = 24


def _http_error(exc: mcp_service.McpCallError) -> HTTPException:
    return HTTPException(
        status_code=_MCP_ERROR_STATUS.get(exc.code, 502), detail=exc.detail
    )


def _normalize_slug_part(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def suggest_mcp_tool_slug(connector_slug: str, remote_name: str) -> str:
    """Stable local slug for an imported remote tool, at most 64 characters.

    The digest covers the original connector slug and remote name, so two
    connectors whose normalized prefixes truncate to the same text still get
    distinct slugs, and a drifted re-import collides instead of silently
    replacing the binding.
    """
    digest = hashlib.sha256(f"{connector_slug}:{remote_name}".encode("utf-8")).hexdigest()[:8]
    connector_part = _normalize_slug_part(connector_slug)[:_MAX_CONNECTOR_SLUG_PREFIX] or "connector"
    prefix = f"mcp-{connector_part}-"
    normalized = _normalize_slug_part(remote_name) or "tool"
    budget = _MAX_TOOL_SLUG_LENGTH - len(prefix) - len(digest) - 1
    if len(normalized) > budget:
        normalized = normalized[:budget].rstrip("-") or "tool"
    return f"{prefix}{normalized}-{digest}"


class McpDiscoveredToolOut(BaseModel):
    """One remote tool as shown to an admin during discovery."""

    name: str
    description: str
    input_schema: dict[str, Any]
    read_only_hint: bool
    supported: bool
    reason: str | None = None
    schema_hash: str | None = None
    suggested_slug: str
    imported_slug: str | None = None


class McpImportRequest(BaseModel):
    tool_names: list[str] = Field(min_length=1, max_length=50)
    acknowledge_risks: bool
    # The hash the admin reviewed at discovery time, one per selected tool.
    # The server re-discovers and refuses the import on drift.
    schema_hashes: dict[str, str]

    @field_validator("tool_names")
    @classmethod
    def _check_names(cls, v: list[str]) -> list[str]:
        for name in v:
            if not isinstance(name, str) or not name or len(name) > 128:
                raise ValueError("tool_names entries must be non-empty strings up to 128 characters")
        if len(set(v)) != len(v):
            raise ValueError("tool_names must not contain duplicates")
        return v

    @field_validator("acknowledge_risks")
    @classmethod
    def _check_ack(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("acknowledge_risks must be true")
        return v

    @model_validator(mode="after")
    def _check_hash_map(self) -> "McpImportRequest":
        if set(self.schema_hashes) != set(self.tool_names):
            raise ValueError("schema_hashes must provide exactly one hash per selected tool")
        for value in self.schema_hashes.values():
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
                raise ValueError("schema_hashes values must be 64 lowercase hex characters")
        return self


class McpImportedToolOut(BaseModel):
    slug: str
    name: str
    tool_name: str


class McpImportResult(BaseModel):
    imported: list[McpImportedToolOut]
    already_imported: list[McpImportedToolOut]


async def _get_mcp_connector(db: DbSession, slug: str) -> Connector:
    """Load an MCP connector owned by the current tenant, or raise.

    The tenant predicate is explicit even though PostgreSQL RLS also applies,
    because this check must hold on every database backend.
    """
    tenant_id = get_current_tenant()
    conditions = [
        Connector.slug == slug,
        Connector.connector_type == "mcp",
        Connector.tenant_id == tenant_id,
    ]
    conn = await db.scalar(select(Connector).where(*conditions))
    if conn is None:
        raise HTTPException(status_code=404, detail="MCP connector not found")
    return conn


async def _discover_or_raise(conn: Connector) -> list[mcp_service.DiscoveredTool]:
    if not mcp_service.mcp_connector_enabled(conn):
        raise HTTPException(status_code=409, detail="The MCP connector is disabled.")
    try:
        credentials = mcp_service.mcp_connector_credentials(conn)
    except mcp_service.McpCallError as exc:
        raise HTTPException(status_code=422, detail=exc.detail) from exc
    try:
        return await mcp_service.discover_tools(conn, credentials)
    except mcp_service.McpCallError as exc:
        raise _http_error(exc) from exc


def _tool_fields(input_schema: dict[str, Any]) -> list[dict[str, str]]:
    """Tool-editor field previews derived from the imported input schema."""
    properties = input_schema.get("properties")
    fields: list[dict[str, str]] = []
    if isinstance(properties, dict):
        for name, spec in properties.items():
            if not isinstance(name, str) or not isinstance(spec, dict):
                continue
            description = spec.get("description")
            fields.append({
                # The property name is the exact argument key the remote
                # schema declares; truncating it would send wrong keys.
                "name": name,
                "description": description[:500] if isinstance(description, str) else "",
            })
    return fields


@router.get("/{slug}/mcp-tools", response_model=list[McpDiscoveredToolOut])
async def list_mcp_tools(slug: str, user: AIAdminUser, db: DbSession) -> list[McpDiscoveredToolOut]:
    """Discover the remote tool catalog of an MCP connector. Read-only."""
    conn = await _get_mcp_connector(db, slug)
    discovered = await _discover_or_raise(conn)
    tenant_id = get_current_tenant()
    imported = await db.scalars(
        select(ToolDefinition).where(
            ToolDefinition.connector_slug == conn.slug,
            ToolDefinition.handler_key == MCP_TOOL_HANDLER,
            ToolDefinition.tenant_id == tenant_id,
        )
    )
    imported_by_remote = {
        (t.resource_scope or {}).get("tool_name"): t.slug
        for t in imported
        if isinstance(t.resource_scope, dict) and t.resource_scope.get("tool_name")
    }
    return [
        McpDiscoveredToolOut(
            name=t.name,
            description=t.description,
            input_schema=t.input_schema,
            read_only_hint=t.read_only_hint,
            supported=t.supported,
            reason=t.reason,
            schema_hash=(
                mcp_service.tool_schema_hash(t.input_schema, t.output_schema)
                if t.supported
                else None
            ),
            suggested_slug=suggest_mcp_tool_slug(conn.slug, t.name),
            imported_slug=imported_by_remote.get(t.name),
        )
        for t in discovered
    ]


@router.post("/{slug}/mcp-tools/import", response_model=McpImportResult)
async def import_mcp_tools(
    slug: str,
    body: McpImportRequest,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
) -> McpImportResult:
    """Import selected remote tools into the tenant's tool catalog.

    Everything persisted comes from the freshly re-discovered server catalog
    and local policy, never from caller-supplied schemas. Re-importing an
    unchanged tool returns the existing definition; a changed schema is a
    409 conflict so an admin reviews before re-importing. The whole import
    is one commit, so a collision rejects everything.
    """
    conn = await _get_mcp_connector(db, slug)
    discovered = await _discover_or_raise(conn)
    by_name = {t.name: t for t in discovered}
    tenant_id = get_current_tenant()

    missing = [n for n in body.tool_names if n not in by_name]
    unsupported = [n for n in body.tool_names if n in by_name and not by_name[n].supported]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Tool(s) not offered by the server: {', '.join(missing)}",
        )
    if unsupported:
        raise HTTPException(
            status_code=422,
            detail=f"Tool(s) are not supported for import: {', '.join(unsupported)}",
        )

    # The admin reviewed the catalog at discovery time; if the server's
    # schemas changed since then, the review is stale and the import is
    # refused before any catalog write.
    drifted = [
        n
        for n in body.tool_names
        if body.schema_hashes[n]
        != mcp_service.tool_schema_hash(by_name[n].input_schema, by_name[n].output_schema)
    ]
    if drifted:
        raise HTTPException(
            status_code=409,
            detail="The remote tool schemas changed. Refresh discovery and review before importing.",
        )

    imported_tools = await db.scalars(
        select(ToolDefinition).where(
            ToolDefinition.connector_slug == conn.slug,
            ToolDefinition.handler_key == MCP_TOOL_HANDLER,
            ToolDefinition.tenant_id == tenant_id,
        )
    )
    existing_by_remote = {
        (t.resource_scope or {}).get("tool_name"): t
        for t in imported_tools
        if isinstance(t.resource_scope, dict) and t.resource_scope.get("tool_name")
    }

    conflicts: list[str] = []
    already: list[ToolDefinition] = []
    to_create: list[mcp_service.DiscoveredTool] = []
    for name in body.tool_names:
        remote = by_name[name]
        new_hash = mcp_service.tool_schema_hash(remote.input_schema, remote.output_schema)
        existing = existing_by_remote.get(name)
        if existing is not None:
            if (existing.resource_scope or {}).get("schema_hash") == new_hash:
                already.append(existing)
            else:
                conflicts.append(name)
            continue
        slug_candidate = suggest_mcp_tool_slug(conn.slug, name)
        slug_taken = await db.scalar(
            select(ToolDefinition).where(
                ToolDefinition.slug == slug_candidate,
                ToolDefinition.tenant_id == tenant_id,
            )
        )
        if slug_taken is not None:
            conflicts.append(name)
            continue
        to_create.append(remote)

    if conflicts:
        raise HTTPException(
            status_code=409,
            detail=(
                "Conflicts for tool(s): " + ", ".join(conflicts) +
                ". Review the tool definitions, delete them, then re-import."
            ),
        )

    created: list[ToolDefinition] = []
    for remote in to_create:
        schema_hash = mcp_service.tool_schema_hash(remote.input_schema, remote.output_schema)
        name = remote.title or remote.name
        description = remote.description or f"MCP tool {remote.name} on connector {conn.slug}"
        tool = ToolDefinition(
            slug=suggest_mcp_tool_slug(conn.slug, remote.name),
            name=name[:200],
            description=description[:2000],
            category="MCP",
            handler_key=MCP_TOOL_HANDLER,
            connector_slug=conn.slug,
            resource_scope={
                "tool_name": remote.name,
                "schema_hash": schema_hash,
            },
            input_schema={
                "json_schema": remote.input_schema,
                "fields": _tool_fields(remote.input_schema),
            },
            read_only=False,
            is_enabled=True,
            tenant_id=tenant_id,
            created_by=user.email,
        )
        db.add(tool)
        created.append(tool)

    await record_audit(
        db,
        actor_email=user.email,
        actor_user_id=user.id,
        action="mcp_tool.import",
        target_type="connector",
        target_id=conn.slug,
        tools=[t.slug for t in created],
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        # A concurrent import or catalog write may have claimed a slug after
        # the preflight check; report a conflict instead of a 500.
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The tool catalog changed during import. Refresh and retry.",
        ) from exc

    runtime = getattr(request.app.state, "runtime", None)
    if runtime is not None:
        await runtime.refresh_graph()

    return McpImportResult(
        imported=[
            McpImportedToolOut(
                slug=t.slug,
                name=t.name,
                tool_name=(t.resource_scope or {}).get("tool_name", ""),
            )
            for t in created
        ],
        already_imported=[
            McpImportedToolOut(
                slug=t.slug,
                name=t.name,
                tool_name=(t.resource_scope or {}).get("tool_name", ""),
            )
            for t in already
        ],
    )
