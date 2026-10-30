import asyncio
from dataclasses import replace
import json
import logging
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import or_, select

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
from app.domains.agents.graph.builder import build_graph, get_builtin_chat_spec, CHAT_AGENT_SLUG
from app.domains.agents.runtime.registry import AgentSpec
from app.core.config import settings
from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.models import AgentSettings, AgentSkill, AgentWorkflow, KnowledgeSource, Skill, ToolDefinition

logger = logging.getLogger(__name__)

_REGISTRY_VERSION_KEY = "agent_runtime:registry_version"


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


class AgentRuntime:
    """Holds the checkpointer resources and one compiled LangGraph per tenant."""

    def __init__(self) -> None:
        self._pool: AsyncConnectionPool | None = None
        self._checkpointer = None
        self._checkpointer_ready = False
        self._registry_version = 0
        self._redis = None
        # ponytail: one graph per tenant, held for the process's lifetime and
        # dropped wholesale on a registry bump. Fine at tens-to-hundreds of
        # tenants; bound it with an LRU if that stops being true.
        self._tenant_graphs: dict[uuid.UUID, tuple[dict[str, AgentSpec], object]] = {}
        self._build_lock = asyncio.Lock()

    @property
    def ready(self) -> bool:
        """Whether the runtime can serve a request. Graphs are compiled lazily
        per tenant, so this is about having a usable checkpointer, not about any
        particular graph existing yet."""
        return self._checkpointer_ready

    def _get_redis(self):
        if self._redis is None:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(settings.redis_url)
        return self._redis

    @property
    def checkpointer(self):
        """Return the current checkpointer (or None if not initialized)."""
        if self._checkpointer is not None:
            return self._checkpointer
        if self._pool is not None:
            self._checkpointer = AsyncPostgresSaver(self._pool)
            return self._checkpointer
        return None

    async def _normalize_sources(self, session, sources: list[str] | None) -> list[str]:
        """
        Resolve any slugs in connected_sources to knowledge_source UUIDs.
        Drop values that can't be resolved.

        Args:
            session: Database session
            sources: List of source IDs (UUIDs or slugs)

        Returns:
            List of normalized source IDs (UUIDs only)
        """
        if not sources:
            return []

        sources = [s for s in sources if isinstance(s, str)]
        slugs = [s for s in sources if not _is_uuid(s)]
        ids = [uuid.UUID(s) for s in sources if _is_uuid(s)]
        result = await session.scalars(select(KnowledgeSource).where(
            KnowledgeSource.tenant_id == get_current_tenant(),
            or_(KnowledgeSource.slug.in_(slugs), KnowledgeSource.id.in_(ids)),
        ))
        found = result.all()
        slug_to_id = {source.slug: str(source.id) for source in found}
        live_ids = {str(source.id) for source in found}
        return [s if _is_uuid(s) else slug_to_id[s] for s in sources
                if (s in live_ids if _is_uuid(s) else s in slug_to_id)]

    async def _load_agent_registry(self, session) -> dict[str, AgentSpec]:
        """Build the agent registry from DB settings."""
        registry: dict[str, AgentSpec] = {}
        result = await session.scalars(select(AgentSettings))
        for row in result.all():
            registry[row.slug] = AgentSpec(
                slug=row.slug,
                name=row.name or row.slug,
                description=row.description or "",
                system_prompt=row.system_prompt,
                default_model=row.llm_model or DEFAULT_MODEL,
                tools=row.tools or [],
                is_orchestrator=row.is_orchestrator if row.is_orchestrator is not None else False,
                is_router=row.is_router if row.is_router is not None else False,
                routes_to=row.routes_to or [],
                agent_type=row.agent_type if row.agent_type else "standard",
                research_config=row.research_config,
                legal_config=row.legal_config,
            )

        if CHAT_AGENT_SLUG not in registry:
            chat_spec = get_builtin_chat_spec()
            registry[CHAT_AGENT_SLUG] = chat_spec
            logger.info("Injected built-in chat agent fallback (not found in DB)")

        return registry

    async def ensure_checkpointer(self) -> None:
        """Run the checkpointer's one-time table setup. Idempotent, and retried
        from get_runtime when it failed at startup (a pod that boots before
        Postgres is reachable)."""
        if self._checkpointer_ready or self._pool is None:
            return
        await AsyncPostgresSaver(self._pool).setup()
        self._checkpointer_ready = True

    async def startup(self) -> None:
        """
        Open the checkpointer pool and prepare its tables.

        Deliberately does not build a graph. A graph needs a tenant's agent
        settings, and there is no tenant at startup -- building one here from
        an unscoped session is exactly how every tenant's agents used to end up
        in a single slug-keyed registry. See for_tenant.
        """
        conninfo = settings.database_url.replace("+asyncpg", "")
        self._pool = AsyncConnectionPool(
            conninfo,
            open=False,
            min_size=min(4, settings.checkpointer_pool_size),
            max_size=settings.checkpointer_pool_size,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
            },
        )
        await self._pool.open()
        try:
            await self.ensure_checkpointer()
        except Exception:
            logger.exception("Checkpointer setup failed at startup - will retry on first request")
            return

        try:
            raw = await self._get_redis().get(_REGISTRY_VERSION_KEY)
            self._registry_version = int(raw) if raw else 0
        except Exception:
            logger.warning("Could not read agent registry version from redis at startup", exc_info=True)

    async def for_tenant(self) -> tuple[dict[str, AgentSpec], object]:
        """The (registry, graph) pair for the tenant currently in context,
        compiled on first use and cached until the registry version moves.

        One graph per tenant, never one shared graph: agent slugs are unique
        only per tenant (uq_agent_settings_tenant_slug), so a single
        slug-keyed registry built from every tenant's rows lets one tenant's
        agent silently overwrite another's, and lets a user name a slug that
        belongs to a tenant that is not theirs.
        """
        tenant_id = get_current_tenant()
        if tenant_id is None:
            raise RuntimeError(
                "Agent graph requested with no tenant in context. HTTP requests "
                "get one from TenantMiddleware, Celery tasks from TenantTask."
            )

        cached = self._tenant_graphs.get(tenant_id)
        if cached is not None:
            return cached

        # ponytail: one lock for all tenants, not one per tenant. Compiling is
        # rare (first request per tenant after a publish); split it if that
        # contention ever shows up in a trace.
        async with self._build_lock:
            cached = self._tenant_graphs.get(tenant_id)
            if cached is not None:
                return cached

            async with tenant_scoped_session() as session:
                registry, agent_settings, workflows = await build_graph_config(session)
            graph = build_graph(
                self.checkpointer,
                agent_registry=registry,
                agent_settings=agent_settings,
                workflows=workflows,
            )
            self._tenant_graphs[tenant_id] = (registry, graph)
            logger.info(
                "Compiled agent graph for tenant=%s with %d agents", tenant_id, len(registry)
            )
            return registry, graph

    def invalidate_local(self) -> None:
        """Drop this process's cached graphs only - no shared-version bump, so
        no other worker is forced to recompile. For callers that need a fresh
        local compile without claiming a registry change."""
        self._tenant_graphs.clear()

    async def refresh_graph(self) -> None:
        """
        Drop this process's cached graphs so they rebuild from current settings,
        and bump the shared version so every other worker process drops its own
        on its next request (see refresh_if_stale).
        """
        self.invalidate_local()
        try:
            self._registry_version = await self._get_redis().incr(_REGISTRY_VERSION_KEY)
        except Exception:
            logger.exception("Failed to bump agent registry version in redis")

    async def refresh_if_stale(self) -> None:
        """
        Cheap per-request check: if another worker process bumped the shared
        registry version (via refresh_graph), drop this process's cached graphs
        so they recompile. This is what makes agent create/publish/deploy
        visible across all uvicorn workers, not just the one that handled the
        mutating request.
        """
        try:
            raw = await self._get_redis().get(_REGISTRY_VERSION_KEY)
        except Exception:
            logger.warning("Could not check agent registry version in redis", exc_info=True)
            return
        remote_version = int(raw) if raw else 0
        if remote_version != self._registry_version:
            self.invalidate_local()
            self._registry_version = remote_version

    async def shutdown(self) -> None:
        """Close the database connection pool."""
        if self._pool is not None:
            await self._pool.close()


def _skill_identity(skill):
    """Stable tie-breaker for duplicate names from legacy or concurrent edits."""
    return str(skill.get("id") or ""), json.dumps(skill, sort_keys=True, ensure_ascii=False, default=str)


def _resolve_skill_names(slug, entries):
    """Keep one skill per name without taking the whole agent offline.

    Agent-scoped skills override shared assignments, then the higher pinned
    revision wins. The admin write path still rejects new duplicate
    assignments; this is a bounded recovery path for rows created before that
    validation or by concurrent edits. The prompt index must stay unique
    because `read_skill` addresses a skill by name.
    """
    kept = {}
    for priority, skill in entries:
        name = skill["name"]
        current = kept.get(name)
        if current is None:
            kept[name] = (priority, skill)
            continue
        current_priority, current_skill = current
        candidate = (priority, int(skill.get("revision") or 1), *_skill_identity(skill))
        existing = (current_priority, int(current_skill.get("revision") or 1), *_skill_identity(current_skill))
        if candidate > existing:
            kept[name] = (priority, skill)
            winner, loser = skill, current_skill
            winner_priority, loser_priority = priority, current_priority
        else:
            winner, loser = current_skill, skill
            winner_priority, loser_priority = current_priority, priority
        if candidate == existing:
            logger.debug("Agent %s has an identical duplicate skill %r; keeping one copy", slug, name)
        else:
            logger.warning(
                "Agent %s has duplicate skill name %r; keeping %s revision %s and ignoring %s revision %s",
                slug, name,
                "agent-scoped" if winner_priority > 1 else "shared", winner.get("revision", 1),
                "agent-scoped" if loser_priority > 1 else "shared", loser.get("revision", 1),
            )
    return [skill for _, skill in sorted(kept.values(), key=lambda item: item[1]["name"])]


async def _load_agent_skills(session, draft_slug=None, draft_skill_ids=None, only_slug=None):
    """Resolve enabled skills and pinned bodies/resources with a small prompt index."""
    from app.domains.agents.services.skill_bundles import runtime_skill
    skills_map: dict[str, list[tuple[int, dict]]] = {}
    query = select(Skill).where(Skill.scope == "agent", Skill.is_enabled.is_(True))
    if only_slug:
        query = query.where(Skill.agent_slug == only_slug)
    for skill in (await session.scalars(query)).all():
        if skill.agent_slug:
            skills_map.setdefault(skill.agent_slug, []).append((2, runtime_skill(skill)))
    query = select(AgentSkill, Skill).join(Skill, AgentSkill.skill_id == Skill.id).where(Skill.scope == "shared", Skill.is_enabled.is_(True))
    if only_slug:
        query = query.where(AgentSkill.agent_slug == only_slug)
    links = (await session.execute(query)).all()
    for link, skill in links:
        if draft_slug == link.agent_slug and draft_skill_ids is not None:
            continue
        skills_map.setdefault(link.agent_slug, []).append((1, runtime_skill(skill, link.revision)))
    if draft_slug and draft_skill_ids is not None:
        agent = await session.scalar(select(AgentSettings).where(AgentSettings.slug == draft_slug))
        pins = ((agent.draft_config or {}).get("skill_revisions") or {}) if agent else {}
        for skill in (await session.scalars(select(Skill).where(Skill.scope == "shared", Skill.is_enabled.is_(True),
                      Skill.id.in_([uuid.UUID(id) for id in draft_skill_ids])))).all():
            skills_map.setdefault(draft_slug, []).append((1, runtime_skill(skill, pins.get(str(skill.id)))))
    return {slug: _resolve_skill_names(slug, entries) for slug, entries in skills_map.items()}


async def load_graph_config_data(
    session,
    slug: str | None = None,
) -> dict:
    """Read every input the graph compiler needs into a JSON-safe dict.

    The returned value is the complete, serializable description of the
    tenant's agent configuration at this moment: agent fields (with the
    target slug's draft overlay recorded for compile-time application),
    resolved skill assignments, enabled workflows, enabled tool definitions,
    and per-agent connected sources already normalized to UUIDs. Evaluation
    runs persist it as their config snapshot so the graph they execute is
    reproducible from the stored value alone.
    """
    import json

    from app.models import AgentSettings as _AS

    result = await session.scalars(select(_AS))
    rows = result.all()

    draft_skill_ids: list[str] | None = None
    if slug:
        draft_row = next((r for r in rows if r.slug == slug and r.draft_config), None)
        if draft_row and "skill_ids" in draft_row.draft_config:
            draft_skill_ids = draft_row.draft_config["skill_ids"]

    skills_map = await _load_agent_skills(
        session,
        draft_slug=slug if draft_skill_ids is not None else None,
        draft_skill_ids=draft_skill_ids,
    )

    workflows: dict[str, list[dict]] = {}
    wf_result = await session.scalars(
        select(AgentWorkflow).where(AgentWorkflow.enabled.is_(True))
    )
    for wf in wf_result.all():
        definition = dict(wf.definition)
        definition["enabled"] = wf.enabled
        base_workflow = {
            "slug": wf.slug,
            "name": wf.name,
            "trigger_description": wf.trigger_description,
            "description": wf.description,
            "definition": definition,
            # Slugs are tenant-unique, so this name never collides across
            # workflows even when the same workflow is assigned to several
            # agents.
            "tool_slug": f"run_{wf.slug}",
        }
        for assigned_slug in wf.assigned_agent_slugs or []:
            workflows.setdefault(assigned_slug, []).append(base_workflow)

    all_tool_definitions = (await session.scalars(select(ToolDefinition))).all()
    tool_definitions = {
        tool.slug: {
            "name": tool.name,
            "description": tool.description,
            "handler_key": tool.handler_key,
            "connector_slug": tool.connector_slug,
            "resource_scope": tool.resource_scope,
            "input_schema": tool.input_schema,
            "category": tool.category,
            "read_only": tool.read_only,
        }
        for tool in all_tool_definitions if tool.is_enabled
    }

    agents: list[dict] = []
    normalizer = AgentRuntime()
    for row in rows:
        draft = row.draft_config if (slug and row.slug == slug and row.draft_config) else None
        entry = {c.name: getattr(row, c.name) for c in row.__table__.columns}
        entry["draft"] = draft
        raw_sources = (
            draft["connected_sources"]
            if (draft and "connected_sources" in draft)
            else row.connected_sources
        )
        entry["normalized_sources"] = await normalizer._normalize_sources(session, raw_sources)
        agents.append(entry)

    data = {
        "agents": agents,
        "skills_map": skills_map,
        "workflows": workflows,
        "tool_definitions": tool_definitions,
        "disabled_tool_slugs": [tool.slug for tool in all_tool_definitions if not tool.is_enabled],
    }
    from app.models import AgentExtension
    data["extension_catalogue"] = {row.slug + '@' + row.version: {
        "manifest": row.manifest, "digest": row.digest, "enabled": row.enabled,
    } for row in (await session.scalars(select(AgentExtension))).all()}
    return json.loads(json.dumps(data, default=str))


def compile_graph_config(
    data: dict,
) -> tuple[dict[str, AgentSpec], dict[str, dict], dict[str, list[dict]]]:
    """Pure compile of (registry, settings_map, workflows) from
    load_graph_config_data output. No DB access - a persisted snapshot
    produces byte-identical settings to the live read it was captured from.
    """
    registry: dict[str, AgentSpec] = {}
    settings_map: dict[str, dict] = {}
    workflows = data["workflows"]
    tool_definitions = data["tool_definitions"]
    skills_map = data["skills_map"]

    for row in data["agents"]:
        draft = row.get("draft")

        def _val(key: str, fallback, _draft=draft):
            if _draft and key in _draft:
                return _draft[key]
            return fallback

        name = _val("name", row["name"] or row["slug"])
        description = _val("description", row["description"] or "")
        system_prompt = _val("system_prompt", row["system_prompt"])
        model_name = _val("llm_model", row["llm_model"])
        tools = [tool for tool in (_val("tools", row["tools"]) or []) if tool not in data.get("disabled_tool_slugs", [])]
        extension_policy = {"active": [], "deny_handlers": []}
        bindings = _val("extensions", row.get("extensions")) or []
        if bindings:
            from app.domains.agents.services.extensions import effective_extensions
            tools, extension_policy = effective_extensions(bindings, data.get("extension_catalogue", {}), tool_definitions, tools)
        is_orchestrator = _val("is_orchestrator", row["is_orchestrator"])
        is_router = _val("is_router", row["is_router"])
        routes_to = _val("routes_to", row["routes_to"])
        connected_connectors = _val("connected_connectors", row["connected_connectors"])
        retrieval_top_k = _val("retrieval_top_k", row["retrieval_top_k"])
        web_search_max_results = _val("web_search_max_results", row["web_search_max_results"])
        jira_tickets_limit = _val("jira_tickets_limit", row["jira_tickets_limit"])
        agent_type = _val("agent_type", row["agent_type"]) or "standard"
        research_config = _val("research_config", row["research_config"])
        legal_config = _val("legal_config", row["legal_config"])
        memory_enabled = _val("memory_enabled", row["memory_enabled"])
        if memory_enabled is None:
            memory_enabled = False

        registry[row["slug"]] = AgentSpec(
            slug=row["slug"],
            name=name,
            description=description,
            system_prompt=system_prompt,
            default_model=model_name or DEFAULT_MODEL,
            tools=tools or [],
            is_orchestrator=bool(is_orchestrator),
            is_router=bool(is_router) if is_router is not None else False,
            routes_to=routes_to or [],
            agent_type=agent_type,
            research_config=research_config,
            legal_config=legal_config,
        )

        sources = row.get("normalized_sources") or []
        settings_map[row["slug"]] = {
            "model": model_name,
            "system_prompt": system_prompt,
            "retrieval_top_k": retrieval_top_k or 5,
            "web_search_max_results": web_search_max_results or 5,
            "jira_tickets_limit": jira_tickets_limit or 20,
            "connected_sources": sources,
            "connected_connectors": connected_connectors or [],
            "selected_tools": tools or [],
            "extension_policy": extension_policy,
            "tool_definitions": tool_definitions,
            "agent_type": agent_type,
            "research_config": research_config,
            "legal_config": legal_config,
            "skills": [] if 'read_skill' in extension_policy['deny_handlers'] else skills_map.get(row["slug"], []),
            "memory_enabled": bool(memory_enabled),
            "allow_uploads": bool(_val("allow_uploads", row.get("allow_uploads", True))),
            "memory_verification_policy": _val("memory_verification_policy", row.get("memory_verification_policy", "always")) or "always",
        }

        if draft:
            logger.info("compile_graph_config: agent=%s using DRAFT config (draft keys=%s)", row["slug"], list(draft.keys()))

    if CHAT_AGENT_SLUG not in registry:
        chat_spec = get_builtin_chat_spec()
        chat_spec = replace(chat_spec, tools=[tool for tool in chat_spec.tools if tool not in data.get("disabled_tool_slugs", [])])
        registry[CHAT_AGENT_SLUG] = chat_spec
        settings_map[CHAT_AGENT_SLUG] = {
            "model": chat_spec.default_model,
            "selected_tools": chat_spec.tools,
            "system_prompt": chat_spec.system_prompt,
            "retrieval_top_k": 5,
            "web_search_max_results": 5,
            "jira_tickets_limit": 20,
            "connected_sources": [],
            "connected_connectors": [],
            "tool_definitions": tool_definitions,
            "agent_type": "standard",
            "research_config": None,
            "legal_config": None,
            "skills": [],
            "memory_enabled": True,
            "allow_uploads": False,
            "memory_verification_policy": "always",
        }
        logger.info("compile_graph_config: injected built-in chat agent fallback")

    return registry, settings_map, workflows


async def build_graph_config(
    session,
    slug: str | None = None,
) -> tuple[dict[str, AgentSpec], dict[str, dict], dict[str, list[dict]]]:
    """
    Build (registry, settings_map, workflows) from the DB. workflows maps
    agent slug -> list of enabled workflow rows assigned to that agent (a
    workflow can be assigned to several agents, and an agent can have
    several assigned), each exposed as a callable tool rather than a single
    hijacking definition.
    """
    from app.domains.agents.services.live_access import fingerprint, snapshot

    data = await load_graph_config_data(session, slug)
    registry, settings_map, workflows = compile_graph_config(data)
    source_policies = {
        str(row.id): fingerprint({"config": row.config, "connector_id": row.connector_id})
        for row in await session.execute(select(KnowledgeSource.id, KnowledgeSource.config, KnowledgeSource.connector_id).where(KnowledgeSource.tenant_id == get_current_tenant()))
    }
    for row in data["agents"]:
        cfg = settings_map[row["slug"]]
        cfg["_live_access"] = snapshot(row, cfg, workflows.get(row["slug"], []))
        cfg["_live_access"]["sources"] = {id: source_policies[id] for id in cfg["connected_sources"] if id in source_policies}
    if CHAT_AGENT_SLUG not in {row["slug"] for row in data["agents"]}:
        cfg = settings_map[CHAT_AGENT_SLUG]
        cfg["_live_access"] = {
            "draft": False, "agent": None,
            "tools": {name: cfg["tool_definitions"].get(name) for name in cfg.get("selected_tools", [])},
            "skills": [], "workflows": {wf["slug"]: wf["definition"] for wf in workflows.get(CHAT_AGENT_SLUG, [])},
        }
    return registry, settings_map, workflows


async def get_runtime(request: Request) -> AgentRuntime:
    """
    Get the agent runtime from the request state.

    If the checkpointer's setup failed at startup but the pool is open, retry it
    here rather than serving 503 for the life of the process. The tenant's graph
    itself is compiled later, by whichever handler calls `for_tenant`.
    """
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent runtime is not ready",
        )
    if not runtime.ready and runtime._pool is not None:
        logger.warning("Checkpointer not ready but pool is open - retrying setup")
        try:
            await runtime.ensure_checkpointer()
        except Exception:
            logger.exception("Lazy checkpointer setup failed")
    if not runtime.ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent runtime is not ready",
        )
    if runtime._pool is not None:
        await runtime.refresh_if_stale()
    return runtime


RuntimeDep = Annotated[AgentRuntime, Depends(get_runtime)]
