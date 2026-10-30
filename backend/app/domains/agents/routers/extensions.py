"""Staff curation and tenant assignment of pinned declarative extensions."""
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession, PlatformDb, PlatformStaff
from app.domains.agents.routers.skills import _refresh_runtime
from app.domains.agents.routers.tools import REGISTERED_HANDLERS
from app.domains.agents.schemas.extensions import ExtensionInstall, ExtensionManifest, ExtensionStatus
from app.domains.agents.services.extensions import manifest_digest
from app.models import AgentExtension, AgentSettings, ToolDefinition

router = APIRouter(tags=['extensions'])


def _out(row):
    return {key: getattr(row, key) for key in ('slug', 'version', 'name', 'description', 'manifest', 'digest', 'enabled')}


@router.get('/platform/extensions')
async def platform_extensions(user: PlatformStaff, db: PlatformDb):
    return [_out(row) for row in (await db.scalars(select(AgentExtension).order_by(AgentExtension.slug, AgentExtension.created_at.desc()))).all()]


@router.post('/platform/extensions', status_code=201)
async def approve_extension(body: ExtensionManifest, user: PlatformStaff, db: PlatformDb, request: Request):
    allowed = set(REGISTERED_HANDLERS) | {'read_skill', 'retrieve', 'search_history'}
    if not set(body.handlers + body.deny_handlers).issubset(allowed):
        raise HTTPException(422, 'Extensions can reference only registered handlers; MCP tools use mcp_tool and tenant connector discovery.')
    if set(body.handlers) & set(body.deny_handlers) or len(set(body.handlers)) != len(body.handlers):
        raise HTTPException(422, 'Extension handlers must be distinct and cannot also be denied.')
    if await db.get(AgentExtension, (body.slug, body.version)):
        raise HTTPException(409, 'This version already exists. Publish a new exact version to change its manifest.')
    manifest = body.model_dump()
    row = AgentExtension(slug=body.slug, version=body.version, name=body.name, description=body.description,
                         manifest=manifest, digest=manifest_digest(manifest), created_by=user.email)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    await _refresh_runtime(request)
    return _out(row)


@router.put('/platform/extensions/{slug}/{version}')
async def extension_status(slug: str, version: str, body: ExtensionStatus, user: PlatformStaff, db: PlatformDb, request: Request):
    row = await db.get(AgentExtension, (slug, version))
    if row is None:
        raise HTTPException(404, 'Extension not found')
    row.enabled = body.enabled
    await db.commit()
    await _refresh_runtime(request)
    return _out(row)


@router.get('/admin/extensions')
async def tenant_extensions(user: AIAdminUser, db: DbSession):
    rows = (await db.scalars(select(AgentExtension).where(AgentExtension.enabled.is_(True)))).all()
    agents = (await db.scalars(select(AgentSettings).where(AgentSettings.tenant_id == user.tenant_id))).all()
    return {'catalogue': [_out(row) for row in rows], 'agents': [{
        'slug': row.slug, 'name': row.name, 'published': row.is_published,
        'assignments': (row.draft_config or {}).get('extensions', row.extensions),
    } for row in agents]}


@router.put('/admin/agents/{agent_slug}/extensions')
async def install_extension(agent_slug: str, body: ExtensionInstall, user: AIAdminUser, db: DbSession, request: Request):
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug, AgentSettings.tenant_id == user.tenant_id).with_for_update())
    extension = await db.get(AgentExtension, (body.slug, body.version))
    if row is None or extension is None:
        raise HTTPException(404, 'Agent or extension not found')
    if row.agent_type not in {'standard', 'coding', 'data_analysis'}:
        raise HTTPException(422, 'This dedicated agent pipeline does not support declarative tool extensions.')
    if not extension.enabled or extension.digest != body.digest:
        raise HTTPException(409, 'The approved extension changed or was revoked. Reload the catalogue.')
    definitions = (await db.scalars(select(ToolDefinition).where(ToolDefinition.tenant_id == user.tenant_id,
                   ToolDefinition.slug.in_(body.tool_slugs), ToolDefinition.is_enabled.is_(True)))).all()
    tools = {tool.slug: tool.handler_key for tool in definitions}
    if len(tools) != len(set(body.tool_slugs)) or not set(tools.values()).issubset(extension.manifest['handlers']):
        raise HTTPException(422, 'Select enabled tenant tools matching the approved extension handlers.')
    if not set(extension.manifest['handlers']).issubset(set(tools.values())):
        raise HTTPException(422, 'Bind at least one enabled tool for every extension handler.')
    binding = {'slug': extension.slug, 'version': extension.version, 'digest': extension.digest, 'tools': tools}
    existing = (row.draft_config or {}).get('extensions', row.extensions) or []
    bindings = [item for item in existing if item['slug'] != extension.slug] + [binding]
    _assign(row, bindings, user.email)
    await db.commit()
    await _refresh_runtime(request)
    return {'assignments': bindings, 'draft': row.is_published}


def _assign(row, bindings, actor):
    if row.is_published:
        row.draft_config = {**(row.draft_config or {}), 'extensions': bindings}
    else:
        row.extensions = bindings
    row.updated_by = actor


@router.delete('/admin/agents/{agent_slug}/extensions/{slug}')
async def uninstall_extension(agent_slug: str, slug: str, user: AIAdminUser, db: DbSession, request: Request):
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug, AgentSettings.tenant_id == user.tenant_id).with_for_update())
    if row is None:
        raise HTTPException(404, 'Agent not found')
    current = (row.draft_config or {}).get('extensions', row.extensions) or []
    _assign(row, [item for item in current if item['slug'] != slug], user.email)
    await db.commit()
    await _refresh_runtime(request)
    return {'draft': row.is_published}
