"""Admin API for reusable, registered agent tool definitions."""

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.domains.agents.schemas.tools import ToolDefinitionCreate, ToolDefinitionOut, ToolDefinitionUpdate
from app.models import Connector, ToolDefinition

router = APIRouter(tags=["admin"])

REGISTERED_HANDLERS = {
    "coding_workspace": ("Coding workspace", "Read, edit and test the repository attached to the current private coding session.", "Coding", False),
    "read_analysis_result": ("Read saved computation", "Read a bounded computation result from the current owned conversation.", "Analysis", True),
    "search_files": ("Search uploaded files", "Search files authorized by the current chat/project turn manifest.", "Files", True),
    "read_file_section": ("Read uploaded file section", "Read a bounded section from the current chat/project turn manifest.", "Files", True),
    "web_search": ("Web search", "Search the web for current public information.", "General", True),
    "create_jira_ticket": ("Create Jira ticket", "Create a Jira ticket for a reported issue.", "Jira", False),
    "get_my_jira_tickets": ("List my Jira tickets", "List the current user's Jira tickets.", "Jira", True),
    "get_jira_ticket": ("Look up Jira ticket", "Look up one of the current user's Jira tickets.", "Jira", True),
    "execute_code": ("Execute analysis code", "Run isolated code for data analysis and charts.", "Analysis", True),
    "snowflake_query": ("Query Snowflake", "Use for live business data from the assigned Snowflake scope; runs read-only SELECT queries.", "Snowflake", True),
    "send_email": ("Send email", "Send one email through the platform mailer. Returns a JSON object with sent/error.", "Communication", False),
    "s3_list_objects": ("List S3 objects", "List objects in the connector's S3 bucket under a prefix.", "Storage", True),
    "s3_get_object": ("Get S3 object", "Read a text object from the connector's S3 bucket (metadata only for large or binary files).", "Storage", True),
    "s3_put_object": ("Put S3 object", "Write text content to a key in the connector's S3 bucket.", "Storage", False),
    "mcp_tool": ("MCP tool", "Tool imported from a remote MCP server via connector discovery.", "MCP", False),
}

CONNECTOR_REQUIRED_FOR = {
    "snowflake_query": "snowflake",
    "s3_list_objects": "s3",
    "s3_get_object": "s3",
    "s3_put_object": "s3",
    "mcp_tool": "mcp",
}
CONNECTOR_ALLOWED_FOR = {"send_email": "smtp"}

# Declared arguments for builtin handlers, seeded onto the ToolDefinition so
# the workflow editor can render one labeled input row per argument instead
# of a single generic input.
BUILTIN_INPUT_SCHEMAS: dict[str, dict] = {
    "send_email": {
        "fields": [
            {"name": "to", "description": "Recipient email address"},
            {"name": "subject", "description": "Email subject line"},
            {"name": "body", "description": "Plain-text email body"},
            {"name": "to_name", "description": "Recipient display name (optional)"},
        ],
    },
    "s3_list_objects": {
        "fields": [
            {"name": "prefix", "description": "Folder prefix to list under, e.g. exports/ (optional)"},
            {"name": "max_keys", "description": "Maximum objects to return, up to 500 (optional)"},
        ],
    },
    "s3_get_object": {
        "fields": [
            {"name": "key", "description": "Object key to read, e.g. reports/q3.txt"},
            {"name": "max_chars", "description": "Maximum characters to return (optional)"},
        ],
    },
    "s3_put_object": {
        "fields": [
            {"name": "key", "description": "Object key to write, e.g. exports/summary.txt"},
            {"name": "content", "description": "Text content to store"},
            {"name": "content_type", "description": "MIME type, defaults to text/plain (optional)"},
        ],
    },
}


async def _validate_connector_binding(
    db: DbSession, handler_key: str, connector_slug: str | None, resource_scope: dict | None = None,
) -> None:
    """Enforce the connector contract for a handler: required connectors
    must be present and resolve to the right connector type; optional ones
    are only type-checked when set. For s3 handlers a resource_scope bucket
    may fill in a credentials-only connector but can never conflict with a
    bucket the connector already pins."""
    required_type = CONNECTOR_REQUIRED_FOR.get(handler_key)
    allowed_type = CONNECTOR_ALLOWED_FOR.get(handler_key)
    if required_type is None and allowed_type is None:
        return
    if not connector_slug:
        if required_type is not None:
            raise HTTPException(status_code=422, detail=f"{handler_key} tools require a {required_type} connector")
        return
    expected = required_type or allowed_type
    connector = await db.scalar(
        select(Connector).where(Connector.slug == connector_slug, Connector.connector_type == expected)
    )
    if connector is None:
        raise HTTPException(status_code=422, detail=f"{handler_key} tools require a {expected} connector")
    if expected == "s3":
        conn_bucket = str((connector.config or {}).get("bucket") or "").strip()
        tool_bucket = str((resource_scope or {}).get("bucket") or "").strip()
        if conn_bucket and tool_bucket and conn_bucket != tool_bucket:
            raise HTTPException(
                status_code=422,
                detail="Tool bucket conflicts with the bucket pinned on the connector",
            )


def _handler_out(handler_key: str, value: tuple[str, str, str, bool]) -> dict:
    name, description, category, read_only = value
    return {"handler_key": handler_key, "name": name, "description": description, "category": category, "read_only": read_only}


async def _refresh_runtime(request: Request) -> None:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()


async def _ensure_builtin_definitions(db: DbSession, user: AIAdminUser) -> None:
    existing = set((await db.scalars(select(ToolDefinition.slug))).all())
    dirty = False
    for handler_key, (name, description, category, read_only) in REGISTERED_HANDLERS.items():
        if handler_key in CONNECTOR_REQUIRED_FOR:
            continue  # connector-bound handlers only exist once an admin creates one
        if handler_key not in existing:
            db.add(ToolDefinition(
                slug=handler_key,
                name=name,
                description=description,
                handler_key=handler_key,
                input_schema=BUILTIN_INPUT_SCHEMAS.get(handler_key),
                category=category,
                read_only=read_only,
                created_by=user.email,
            ))
            dirty = True
            continue
        schema = BUILTIN_INPUT_SCHEMAS.get(handler_key)
        if schema:
            row = await db.scalar(select(ToolDefinition).where(ToolDefinition.slug == handler_key))
            if row is not None and not row.input_schema:
                row.input_schema = schema
                dirty = True
    if dirty:
        await db.commit()


@router.get("/admin/tool-definitions/handlers")
async def list_registered_handlers(user: AIAdminUser):
    return [_handler_out(key, value) for key, value in REGISTERED_HANDLERS.items()]


@router.get("/admin/tool-definitions", response_model=list[ToolDefinitionOut])
async def list_tool_definitions(user: AIAdminUser, db: DbSession):
    await _ensure_builtin_definitions(db, user)
    result = await db.scalars(select(ToolDefinition).order_by(ToolDefinition.category, ToolDefinition.name))
    return [tool for tool in result.all() if tool.handler_key not in CONNECTOR_REQUIRED_FOR or tool.connector_slug]


@router.post("/admin/tool-definitions", response_model=ToolDefinitionOut, status_code=status.HTTP_201_CREATED)
async def create_tool_definition(
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: ToolDefinitionCreate,
):
    if body.handler_key not in REGISTERED_HANDLERS:
        raise HTTPException(status_code=422, detail="Unknown registered tool handler")
    if body.handler_key == "mcp_tool":
        raise HTTPException(
            status_code=422,
            detail="MCP tools are imported through connector discovery, not created here",
        )
    await _validate_connector_binding(db, body.handler_key, body.connector_slug, body.resource_scope)
    existing = await db.scalar(select(ToolDefinition).where(ToolDefinition.slug == body.slug))
    if existing:
        raise HTTPException(status_code=409, detail="Tool slug already exists")
    payload = body.model_dump()
    if not payload.get("input_schema"):
        payload["input_schema"] = BUILTIN_INPUT_SCHEMAS.get(body.handler_key)
    tool = ToolDefinition(**payload, created_by=user.email)
    db.add(tool)
    await db.commit()
    await db.refresh(tool)
    await _refresh_runtime(request)
    return tool


@router.put("/admin/tool-definitions/{slug}", response_model=ToolDefinitionOut)
async def update_tool_definition(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: ToolDefinitionUpdate,
):
    tool = await db.scalar(select(ToolDefinition).where(ToolDefinition.slug == slug))
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool definition not found")
    update = body.model_dump(exclude_unset=True)
    if tool.handler_key == "mcp_tool":
        # The remote binding is immutable after import: a changed remote
        # schema means a new import decision, not an in-place edit.
        for field in ("connector_slug", "resource_scope", "input_schema"):
            if field in update and update[field] != getattr(tool, field):
                raise HTTPException(
                    status_code=422,
                    detail=f"{field} is immutable for MCP tools; delete and re-import via the connector instead",
                )
    await _validate_connector_binding(
        db, tool.handler_key,
        update.get("connector_slug", tool.connector_slug),
        update.get("resource_scope", tool.resource_scope),
    )
    for field, value in update.items():
        setattr(tool, field, value)
    await db.commit()
    await db.refresh(tool)
    await _refresh_runtime(request)
    return tool


@router.delete("/admin/tool-definitions/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tool_definition(slug: str, user: AIAdminUser, db: DbSession, request: Request):
    tool = await db.scalar(select(ToolDefinition).where(ToolDefinition.slug == slug))
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool definition not found")
    await db.delete(tool)
    await db.commit()
    await _refresh_runtime(request)
