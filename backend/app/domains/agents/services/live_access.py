"""Reauthorize live graph boundaries against current tenant-owned grants.

The compiler supplies the snapshot; model arguments cannot enable/replace it.
Changes stop the old run rather than widening its already-bound capabilities.
Already-running external requests cannot be retroactively revoked.
"""
import hashlib
import json
import uuid
from types import SimpleNamespace

from sqlalchemy import select

from app.core.errors import AppError, ErrorCode
from app.core.execution_context import current_context
from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.models import AgentApiKey, AgentSettings, AgentWorkflow, Connector, Conversation, KnowledgeSource, ToolDefinition, User

_POLICY_FIELDS = (
    "tools", "connected_sources", "connected_connectors", "allow_uploads", "memory_enabled",
    "is_router", "is_orchestrator", "routes_to", "visibility", "allowed_users", "beta_users", "is_published",
    "research_config", "legal_config", "extensions",
)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def agent_policy(row, draft):
    policy = {key: row.get(key) for key in _POLICY_FIELDS}
    if draft:
        policy["draft_config"] = row.get("draft_config")
    return fingerprint(policy)


def snapshot(row, cfg, workflows):
    return {
        "draft": bool(row.get("draft")),
        "agent": agent_policy(row, bool(row.get("draft"))),
        "tools": {slug: cfg.get("tool_definitions", {}).get(slug) for slug in cfg.get("selected_tools", [])},
        "skills": sorted(cfg.get("skills") or [], key=lambda item: json.dumps(item, sort_keys=True)),
        "workflows": {wf["slug"]: wf["definition"] for wf in workflows},
    }


def denied():
    return AppError(
        ErrorCode.PERMISSION_DENIED,
        detail="Agent or source access changed during this run. Start a new request using the current permissions.",
    )


async def require_live_access(state, slug, cfg):
    grant = cfg.get("_live_access")
    if grant is None:
        # Hand-built offline/synthetic graphs and frozen evaluation snapshots
        # have no compiler-installed live policy. Never read this from state.
        return
    tenant = get_current_tenant()
    ctx = current_context()
    actor = state.get("user_id") or (ctx.user_id if ctx else None)
    try:
        actor = uuid.UUID(str(actor))
    except (ValueError, TypeError):
        raise denied() from None
    if tenant is None:
        raise denied()
    from app.domains.agents.services.visibility import agent_allowed

    async with tenant_scoped_session() as db:
        from app.models import AgentExtension
        for expected in (cfg.get('extension_policy') or {}).get('active', []):
            extension = await db.get(AgentExtension, (expected['slug'], expected['version']))
            if extension is None or not extension.enabled or extension.digest != expected['digest']:
                raise denied()
        if ctx and ctx.actor_type == "api_key":
            try:
                key_id = uuid.UUID(str(ctx.actor_id))
            except (ValueError, TypeError):
                raise denied() from None
            key = await db.scalar(select(AgentApiKey.id).where(
                AgentApiKey.id == key_id, AgentApiKey.tenant_id == tenant,
                AgentApiKey.created_by == actor, AgentApiKey.revoked_at.is_(None),
                AgentApiKey.agent_slug == (state.get("orchestrator_agent") or ctx.agent_slug or slug),
            ))
            if key is None:
                raise denied()
        user_row = (await db.execute(select(User.id, User.email, User.role).where(
            User.id == actor, User.tenant_id == tenant, User.is_active.is_(True),
        ))).mappings().one_or_none()
        if user_row is None:
            raise denied()
        row = (await db.execute(select(AgentSettings.__table__).where(
            AgentSettings.slug == slug, AgentSettings.tenant_id == tenant,
        ))).mappings().one_or_none()
        if not agent_allowed(SimpleNamespace(**row) if row else None, slug, SimpleNamespace(**user_row)):
            raise denied()
        if (row is None and grant["agent"] is not None) or (row is not None and agent_policy(row, grant["draft"]) != grant["agent"]):
            raise denied()

        tools = list((await db.execute(select(ToolDefinition.__table__).where(
            ToolDefinition.tenant_id == tenant, ToolDefinition.slug.in_(grant["tools"]),
        ))).mappings()) if grant["tools"] else []
        current_tools = {tool["slug"]: tool for tool in tools}
        for name, expected in grant["tools"].items():
            current = current_tools.get(name)
            if current is not None and not current["is_enabled"]:
                raise denied()
            if expected is not None:
                if current is None or any(current[key] != value for key, value in expected.items()):
                    raise denied()
            elif current is not None:
                # A newly introduced definition may bind a different handler.
                raise denied()

        draft = row.get("draft_config") if grant["draft"] else None
        shared_ids = (draft or {}).get("skill_ids")
        from app.domains.agents.runtime.loader import _load_agent_skills
        current_skills = await _load_agent_skills(db, slug if shared_ids is not None else None, shared_ids, only_slug=slug)
        skills = current_skills.get(slug, [])
        if 'read_skill' in (cfg.get('extension_policy') or {}).get('deny_handlers', []):
            skills = []
        if fingerprint(sorted(skills, key=lambda item: json.dumps(item, sort_keys=True))) != fingerprint(grant["skills"]):
            raise denied()

        workflows = (await db.execute(select(
            AgentWorkflow.slug, AgentWorkflow.definition, AgentWorkflow.assigned_agent_slugs,
        ).where(AgentWorkflow.tenant_id == tenant, AgentWorkflow.enabled.is_(True)))).mappings()
        current_workflows = {
            wf["slug"]: {**(wf["definition"] or {}), "enabled": True}
            for wf in workflows if slug in (wf["assigned_agent_slugs"] or [])
        }
        if fingerprint(current_workflows) != fingerprint(grant["workflows"]):
            raise denied()
        source_ids = cfg.get("connected_sources") or []
        if source_ids:
            source_uuids = [uuid.UUID(id) for id in source_ids]
            live_sources = {str(row.id): fingerprint({"config": row.config, "connector_id": row.connector_id}) for row in await db.execute(select(KnowledgeSource.id, KnowledgeSource.config, KnowledgeSource.connector_id).where(
                KnowledgeSource.tenant_id == tenant, KnowledgeSource.id.in_(source_uuids),
            ))}
            if set(live_sources) != set(source_ids) or live_sources != grant.get("sources", live_sources):
                raise denied()
        connectors = set(cfg.get("connected_connectors") or []) | {
            definition["connector_slug"] for definition in grant["tools"].values()
            if definition and definition.get("connector_slug")
        }
        if connectors:
            existing = set(await db.scalars(select(Connector.slug).where(
                Connector.tenant_id == tenant, Connector.slug.in_(connectors),
            )))
            if existing != connectors:
                raise denied()
        if state.get("conversation_id"):
            conversation = (await db.execute(select(Conversation.id, Conversation.project_id).where(
                Conversation.id == uuid.UUID(str(state["conversation_id"])),
                Conversation.user_id == actor, Conversation.tenant_id == tenant,
            ))).one_or_none()
            if conversation is None:
                raise denied()
            if "_project_scope" in state and (str(conversation.project_id) if conversation.project_id else None) != state["_project_scope"]:
                raise denied()
    # Files are independently authorized against their current owner, project,
    # retention and storage version before reuse, not just at turn creation.
    if state.get("file_manifest"):
        from app.domains.chat.services.file_context import authorized_spreadsheets
        files = await authorized_spreadsheets(state, state["file_manifest"])
        expected = {file["id"] for file in state["file_manifest"] if file.get("status") in {None, "ready"}}
        if {file["id"] for file in files} != expected:
            raise denied()
