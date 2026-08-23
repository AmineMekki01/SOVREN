"""Admin API for reusable, registered agent tool definitions."""

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.domains.agents.schemas.tools import ToolDefinitionCreate, ToolDefinitionOut, ToolDefinitionUpdate
from app.models import Connector, ToolDefinition

router = APIRouter(tags=["admin"])

REGISTERED_HANDLERS = {
    "web_search": ("Web search", "Search the web for current public information.", "General", True),
    "create_jira_ticket": ("Create Jira ticket", "Create a Jira ticket for a reported issue.", "Jira", False),
    "get_my_jira_tickets": ("List my Jira tickets", "List the current user's Jira tickets.", "Jira", True),
    "get_jira_ticket": ("Look up Jira ticket", "Look up one of the current user's Jira tickets.", "Jira", True),
    "execute_code": ("Execute analysis code", "Run isolated code for data analysis and charts.", "Analysis", True),
    "snowflake_query": ("Query Snowflake", "Use for live business data from the assigned Snowflake scope; runs read-only SELECT queries.", "Snowflake", True),
}


def _handler_out(handler_key: str, value: tuple[str, str, str, bool]) -> dict:
    name, description, category, read_only = value
    return {"handler_key": handler_key, "name": name, "description": description, "category": category, "read_only": read_only}


async def _refresh_runtime(request: Request) -> None:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()


async def _ensure_builtin_definitions(db: DbSession, user: AIAdminUser) -> None:
    existing = set((await db.scalars(select(ToolDefinition.slug))).all())
    for handler_key, (name, description, category, read_only) in REGISTERED_HANDLERS.items():
        if handler_key == "snowflake_query":
            continue
        if handler_key not in existing:
            db.add(ToolDefinition(
                slug=handler_key,
                name=name,
                description=description,
                handler_key=handler_key,
                category=category,
                read_only=read_only,
                created_by=user.email,
            ))
    if len(existing) < len(REGISTERED_HANDLERS):
        await db.commit()


@router.get("/admin/tool-definitions/handlers")
async def list_registered_handlers(user: AIAdminUser):
    return [_handler_out(key, value) for key, value in REGISTERED_HANDLERS.items()]


@router.get("/admin/tool-definitions", response_model=list[ToolDefinitionOut])
async def list_tool_definitions(user: AIAdminUser, db: DbSession):
    await _ensure_builtin_definitions(db, user)
    result = await db.scalars(select(ToolDefinition).order_by(ToolDefinition.category, ToolDefinition.name))
    return [tool for tool in result.all() if tool.handler_key != "snowflake_query" or tool.connector_slug]


@router.post("/admin/tool-definitions", response_model=ToolDefinitionOut, status_code=status.HTTP_201_CREATED)
async def create_tool_definition(
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: ToolDefinitionCreate,
):
    if body.handler_key not in REGISTERED_HANDLERS:
        raise HTTPException(status_code=422, detail="Unknown registered tool handler")
    if body.handler_key == "snowflake_query":
        if not body.connector_slug:
            raise HTTPException(status_code=422, detail="Snowflake tools require a connector")
        connector = await db.scalar(select(Connector).where(Connector.slug == body.connector_slug, Connector.connector_type == "snowflake"))
        if connector is None:
            raise HTTPException(status_code=422, detail="Snowflake connector not found")
    existing = await db.scalar(select(ToolDefinition).where(ToolDefinition.slug == body.slug))
    if existing:
        raise HTTPException(status_code=409, detail="Tool slug already exists")
    tool = ToolDefinition(**body.model_dump(), created_by=user.email)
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
    if tool.handler_key == "snowflake_query":
        connector_slug = update.get("connector_slug", tool.connector_slug)
        if not connector_slug:
            raise HTTPException(status_code=422, detail="Snowflake tools require a connector")
        connector = await db.scalar(select(Connector).where(Connector.slug == connector_slug, Connector.connector_type == "snowflake"))
        if connector is None:
            raise HTTPException(status_code=422, detail="Snowflake connector not found")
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
