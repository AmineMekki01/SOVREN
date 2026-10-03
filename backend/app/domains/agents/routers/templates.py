"""Admin agent template gallery API."""

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.domains.agents.routers.admin import _default_llm_model, _fill_missing_model_defaults
from app.domains.agents.runtime.singleton_agents import SINGLETON_AGENT_SLUGS
from app.domains.agents.templates import load_all_templates, load_template
from app.models import AgentSettings, AgentWorkflow, Skill
from app.domains.agents.schemas.settings import (
    AgentSettingOut,
    AgentTemplateDeployRequest,
    AgentTemplateDetailOut,
    AgentTemplateOut,
)

router = APIRouter(prefix="/admin/agent-templates", tags=["admin"])


@router.get("", response_model=list[AgentTemplateOut])
async def list_agent_templates(user: AIAdminUser) -> list[AgentTemplateOut]:
    """List all available agent templates (metadata only)."""
    templates = load_all_templates()
    return [
        AgentTemplateOut(
            id=t["id"],
            name=t.get("name", t["id"]),
            description=t.get("description"),
            tags=t.get("tags", []),
        )
        for t in templates
    ]


@router.get("/{template_id}", response_model=AgentTemplateDetailOut)
async def get_agent_template(template_id: str, user: AIAdminUser) -> AgentTemplateDetailOut:
    """Get a single template with full config for preview."""
    data = load_template(template_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return AgentTemplateDetailOut(
        id=data["id"],
        name=data.get("name", data["id"]),
        description=data.get("description"),
        tags=data.get("tags", []),
        agent_config=data.get("agent_config", {}),
        workflows=data.get("workflows", []),
    )


@router.post("/{template_id}/deploy", response_model=AgentSettingOut, status_code=201)
async def deploy_agent_template(
    template_id: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentTemplateDeployRequest,
) -> AgentSettingOut:
    """Create an unpublished agent from a template so the admin can review and publish it later."""
    template = load_template(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")

    agent_config: dict = dict(template.get("agent_config", {}))
    agent_type = agent_config.get("agent_type") or "standard"
    effective_slug = body.slug
    if agent_type in SINGLETON_AGENT_SLUGS:
        existing_of_type = await db.scalar(select(AgentSettings).where(AgentSettings.agent_type == agent_type))
        if existing_of_type:
            raise HTTPException(
                status_code=409,
                detail=f"An agent of type '{agent_type}' already exists ('{existing_of_type.slug}') -- only one is allowed per tenant.",
            )
        effective_slug = SINGLETON_AGENT_SLUGS[agent_type]

    existing = await db.scalar(select(AgentSettings).where(AgentSettings.slug == effective_slug))
    if existing:
        raise HTTPException(status_code=409, detail="Agent slug already exists")

    agent_config["slug"] = effective_slug
    if body.name is not None:
        agent_config["name"] = body.name
    if body.description is not None:
        agent_config["description"] = body.description
    if "created_by" not in agent_config or not agent_config["created_by"]:
        agent_config["created_by"] = user.email.strip().lower()
    if "retrieval_enabled" not in agent_config:
        agent_config["retrieval_enabled"] = bool(agent_config.get("connected_sources"))
    if not agent_config.get("llm_model"):
        agent_config["llm_model"] = await _default_llm_model(db)
    _fill_missing_model_defaults(agent_config, agent_config["llm_model"])

    tools = agent_config.get("tools") or []
    if isinstance(tools, list):
        agent_config["tools"] = [t for t in tools if t != "retrieve"]

    if agent_config.get("visibility") == "restricted":
        allowed = [str(e).strip().lower() for e in (agent_config.get("allowed_users") or []) if str(e).strip()]
        owner = str(agent_config.get("created_by") or user.email).strip().lower()
        if owner not in allowed:
            allowed.insert(0, owner)
        agent_config["allowed_users"] = allowed

    agent_row = AgentSettings(**agent_config)
    agent_row.updated_by = user.email
    db.add(agent_row)
    await db.flush()
    await db.refresh(agent_row)

    for wf_def in template.get("workflows", []):
        # Workflow slugs are unique per tenant (not per owner) now, so
        # namespace with the new agent's slug -- otherwise deploying this
        # template a second time would collide with the first deploy's
        # workflow row.
        wf_row = AgentWorkflow(
            slug=f"{effective_slug}-{wf_def.get('slug') or 'main'}",
            name=wf_def.get("name", "Untitled Workflow"),
            description=wf_def.get("description"),
            enabled=wf_def.get("enabled", False),
            definition=wf_def.get("definition", {}),
            assigned_agent_slugs=[effective_slug],
        )
        db.add(wf_row)

    for skill_def in template.get("skills", []):
        db.add(Skill(
            name=skill_def["name"],
            description=skill_def["description"],
            content=skill_def.get("content", ""),
            scope="agent",
            agent_slug=effective_slug,
            is_enabled=skill_def.get("is_enabled", True),
            created_by=user.email,
        ))

    await db.commit()
    await db.refresh(agent_row)


    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    return AgentSettingOut.model_validate(agent_row)
