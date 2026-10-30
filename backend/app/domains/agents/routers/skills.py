"""Admin skills API."""

import uuid
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.models import AgentSettings, AgentSkill, Skill
from app.domains.agents.schemas.skills import AgentSkillAssign, AgentSkillBatchUpdate, SkillCreate, SkillOut, SkillUpdate, SkillBundle, SkillPin
from app.domains.agents.services.skill_bundles import bundle_digest, publish_revision, skill_snapshot, validate_bundle

router = APIRouter(tags=["admin"])


async def _refresh_runtime(request: Request) -> None:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()


def _touch_agent(agent: AgentSettings | None, user_email: str) -> None:
    """Stamp who last changed the agent's effective configuration.

    Skill create/edit/delete/assign calls mutate draft_config or AgentSkill
    links without going through the settings endpoints, so they stamp the row
    here. The DB trigger bumps updated_at on the resulting UPDATE.
    """
    if agent is not None:
        agent.updated_by = user_email


async def _get_published_skill_ids(db, slug: str) -> list[str]:
    """Get the current published shared skill IDs for an agent."""
    result = await db.execute(
        select(AgentSkill.skill_id).where(AgentSkill.agent_slug == slug)
    )
    return [str(row[0]) for row in result.all()]


async def _save_draft_skill_ids(db, slug: str, skill_ids: list[str], user_email: str) -> None:
    """Store skill_ids in draft_config for a published agent."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    draft = dict(row.draft_config or {})
    draft["skill_ids"] = skill_ids
    pins = {str(link.skill_id): link.revision for link in (await db.scalars(select(AgentSkill).where(AgentSkill.agent_slug == slug))).all()}
    pins.update(draft.get("skill_revisions") or {})
    available = {str(skill.id): skill for skill in (await db.scalars(select(Skill).where(Skill.id.in_([UUID(id) for id in skill_ids])))).all()}
    if len(available) != len(set(skill_ids)):
        raise HTTPException(422, "One or more selected skills are unavailable.")
    names = [skill.name for skill in available.values()]
    own_names = list(await db.scalars(select(Skill.name).where(Skill.agent_slug == slug, Skill.scope == "agent")))
    if len(set(names + own_names)) != len(names + own_names):
        raise HTTPException(422, "An agent cannot have two skills with the same name.")
    draft["skill_revisions"] = {id: pins.get(id) or available[id].revision for id in skill_ids}
    row.draft_config = draft
    row.updated_by = user_email
    await db.commit()


def _skill_out_from_body(skill_id: UUID, body: dict, agent_slug: str, created_by: str | None, created_at: datetime, updated_at: datetime) -> SkillOut:
    """Build a SkillOut for a skill that only exists as a staged draft.create/edit
    (no real Skill row backing it yet, or the real row's content is stale)."""
    return SkillOut(
        id=skill_id,
        name=body["name"],
        description=body["description"],
        content=body.get("content", ""),
        scope="agent",
        agent_slug=agent_slug,
        is_enabled=body.get("is_enabled", True),
        created_by=created_by,
        created_at=created_at,
        updated_at=updated_at,
    )


@router.get("/admin/skills", response_model=list[SkillOut])
async def list_all_skills(user: AIAdminUser, db: DbSession):
    result = await db.execute(select(Skill).order_by(Skill.created_at.desc()))
    return result.scalars().all()


@router.post("/admin/skill-bundles/preview")
async def preview_bundle(body: SkillBundle, user: AIAdminUser):
    value = {**validate_bundle(body.files), "source": body.source}
    return {**value, "digest": bundle_digest(value), "files": body.files}


@router.post("/admin/skill-bundles/archive-preview")
async def preview_archive(file: UploadFile, user: AIAdminUser):
    import io
    import stat
    import zipfile
    raw = await file.read(512_001)
    if len(raw) > 512_000:
        raise HTTPException(422, "Bundle archive exceeds 512 KB.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if not 1 <= len(entries) <= 64 or sum(entry.file_size for entry in entries) > 256_000:
                raise ValueError("Bundle must contain 1–64 files and at most 256 KB of text.")
            files = {}
            for entry in entries:
                if entry.file_size > 64_000 or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1:
                    raise ValueError("Bundle contains an oversized, linked or encrypted file.")
                if entry.filename in files:
                    raise ValueError("Bundle has duplicate file paths.")
                files[entry.filename] = archive.read(entry).decode("utf-8")
    except (ValueError, UnicodeError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise HTTPException(422, "Invalid text bundle archive.") from exc
    return await preview_bundle(SkillBundle(files=files, source=file.filename), user)


@router.post("/admin/skill-bundles", response_model=SkillOut, status_code=201)
async def import_bundle(body: SkillBundle, user: AIAdminUser, db: DbSession, request: Request):
    value = validate_bundle(body.files)
    if await db.scalar(select(Skill.id).where(Skill.tenant_id == user.tenant_id, Skill.scope == "shared", Skill.name == value["name"])):
        raise HTTPException(409, "This skill name already exists. Publish a new revision from its detail view.")
    skill = Skill(**value, source=body.source or "Imported SKILL.md bundle", scope="shared", created_by=user.email)
    db.add(skill)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.get("/admin/skills/{skill_id}/revisions")
async def revisions(skill_id: UUID, user: AIAdminUser, db: DbSession):
    skill = await db.scalar(select(Skill).where(Skill.id == skill_id, Skill.tenant_id == user.tenant_id))
    if skill is None:
        raise HTTPException(404, "Skill not found")
    return [{**value, "digest": bundle_digest(value)} for value in [*(skill.revision_history or []), skill_snapshot(skill)]]


@router.post("/admin/skills/{skill_id}/bundle", response_model=SkillOut)
async def replace_bundle(skill_id: UUID, body: SkillBundle, user: AIAdminUser, db: DbSession, request: Request):
    skill = await db.scalar(select(Skill).where(Skill.id == skill_id, Skill.tenant_id == user.tenant_id).with_for_update())
    if skill is None:
        raise HTTPException(404, "Skill not found")
    if body.expected_revision != skill.revision:
        raise HTTPException(409, "The skill changed. Reload its current revision before publishing.")
    if skill.scope != 'shared':
        raise HTTPException(422, 'Publish agent-specific skill changes through the agent draft editor.')
    value = {**validate_bundle(body.files), "source": body.source or skill.source}
    if await db.scalar(select(Skill.id).where(Skill.tenant_id == user.tenant_id, Skill.id != skill.id, Skill.scope == skill.scope, Skill.name == value["name"], Skill.agent_slug == skill.agent_slug)):
        raise HTTPException(409, "Another skill already uses this name.")
    publish_revision(skill, value)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.post("/admin/skills/{skill_id}/rollback", response_model=SkillOut)
async def rollback_skill(skill_id: UUID, body: SkillPin, user: AIAdminUser, db: DbSession, request: Request):
    skill = await db.scalar(select(Skill).where(Skill.id == skill_id, Skill.tenant_id == user.tenant_id).with_for_update())
    if skill is None:
        raise HTTPException(404, "Skill not found")
    if skill.scope != 'shared':
        raise HTTPException(422, 'Publish agent-specific skill changes through the agent draft editor.')
    value = skill_snapshot(skill, body.revision)
    if await db.scalar(select(Skill.id).where(Skill.tenant_id == user.tenant_id, Skill.id != skill.id, Skill.scope == 'shared', Skill.name == value['name'])):
        raise HTTPException(409, 'Another skill uses this historical name. Resolve the name conflict before rollback.')
    publish_revision(skill, value)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.post("/admin/skills", response_model=SkillOut, status_code=status.HTTP_201_CREATED)
async def create_skill(user: AIAdminUser, db: DbSession, request: Request, body: SkillCreate):
    skill = Skill(
        name=body.name,
        description=body.description,
        content=body.content,
        scope=body.scope,
        agent_slug=body.agent_slug,
        is_enabled=body.is_enabled,
        created_by=user.email,
    )
    db.add(skill)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.put("/admin/skills/{skill_id}", response_model=SkillOut)
async def update_skill(user: AIAdminUser, db: DbSession, request: Request, skill_id: UUID, body: SkillUpdate):
    skill = await db.scalar(select(Skill).where(Skill.id == skill_id).with_for_update())
    if not skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    changes = body.model_dump(exclude_unset=True)
    if any(key in changes for key in ("name", "description", "content")):
        publish_revision(skill, changes)
    for field, value in changes.items():
        setattr(skill, field, value)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.delete("/admin/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_skill(user: AIAdminUser, db: DbSession, request: Request, skill_id: UUID):
    skill = await db.get(Skill, skill_id)
    if not skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    await db.delete(skill)
    await db.commit()
    await _refresh_runtime(request)


@router.get("/admin/agents/{slug}/skills", response_model=list[SkillOut])
async def list_agent_skills(user: AIAdminUser, db: DbSession, slug: str):
    """List the skills visible to this agent in the admin console.

    For a published agent with pending skill_creates/skill_edits/skill_deletes
    in draft_config, per-agent skills are shown as they'd look AFTER publish
    (mirroring how shared-skill assignment already shows the draft skill_ids
    view rather than the live AgentSkill links) -- the underlying Skill rows
    aren't touched until publish_agent applies the draft.
    """
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))

    per_agent_result = await db.execute(
        select(Skill).where(Skill.agent_slug == slug, Skill.scope == "agent").order_by(Skill.created_at.desc())
    )
    per_agent_skills = list(per_agent_result.scalars().all())

    draft = agent.draft_config if (agent and agent.is_published and agent.draft_config) else None

    if draft and (draft.get("skill_creates") or draft.get("skill_edits") or draft.get("skill_deletes")):
        deletes = set(draft.get("skill_deletes", []))
        edits = draft.get("skill_edits", {})
        per_agent_out: list[SkillOut] = []
        for skill in per_agent_skills:
            sid = str(skill.id)
            if sid in deletes:
                continue
            if sid in edits:
                merged = {
                    "name": skill.name, "description": skill.description,
                    "content": skill.content, "is_enabled": skill.is_enabled,
                    **edits[sid],
                }
                per_agent_out.append(_skill_out_from_body(skill.id, merged, slug, skill.created_by, skill.created_at, skill.updated_at))
            else:
                per_agent_out.append(SkillOut.model_validate(skill))

        now = datetime.now(timezone.utc)
        for pending_id, body in draft.get("skill_creates", {}).items():
            per_agent_out.append(_skill_out_from_body(uuid.UUID(pending_id), body, slug, user.email, now, now))
    else:
        per_agent_out = [SkillOut.model_validate(s) for s in per_agent_skills]

    draft_skill_ids = None
    if draft and "skill_ids" in draft:
        draft_skill_ids = draft["skill_ids"]

    if draft_skill_ids is not None:
        draft_uuids = [uuid.UUID(sid) for sid in draft_skill_ids if sid]
        shared_skills = []
        if draft_uuids:
            shared_result = await db.execute(
                select(Skill).where(Skill.id.in_(draft_uuids)).order_by(Skill.created_at.desc())
            )
            shared_skills = shared_result.scalars().all()
    else:
        assigned_ids = await db.execute(
            select(AgentSkill.skill_id).where(AgentSkill.agent_slug == slug)
        )
        assigned_id_list = [row[0] for row in assigned_ids]
        shared_skills = []
        if assigned_id_list:
            shared_result = await db.execute(
                select(Skill).where(Skill.id.in_(assigned_id_list)).order_by(Skill.created_at.desc())
            )
            shared_skills = shared_result.scalars().all()
    pins = {str(link.skill_id): link.revision for link in (await db.scalars(select(AgentSkill).where(AgentSkill.agent_slug == slug))).all()}
    pins.update((draft or {}).get("skill_revisions") or {})
    return per_agent_out + [SkillOut.model_validate(skill).model_copy(update={"assigned_revision": pins.get(str(skill.id))}) for skill in shared_skills]


@router.post("/admin/agents/{slug}/skills", response_model=SkillOut, status_code=status.HTTP_201_CREATED)
async def create_agent_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, body: SkillCreate):
    """Create a per-agent skill.

    On a published agent this doesn't touch the live agent at all: the skill
    body is staged in draft_config["skill_creates"] (same pattern already
    used for shared-skill assignment's skill_ids) and only becomes a real
    Skill row -- and takes effect on the running agent -- when the draft is
    published. This is what makes the agent show "unpublished changes" after
    adding a skill, instead of the change silently going live immediately.
    """
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))

    if agent is not None and agent.is_published:
        draft = dict(agent.draft_config or {})
        creates = dict(draft.get("skill_creates", {}))
        pending_id = str(uuid.uuid4())
        creates[pending_id] = {
            "name": body.name, "description": body.description,
            "content": body.content, "is_enabled": body.is_enabled,
        }
        draft["skill_creates"] = creates
        agent.draft_config = draft
        _touch_agent(agent, user.email)
        await db.commit()
        now = datetime.now(timezone.utc)
        return _skill_out_from_body(uuid.UUID(pending_id), creates[pending_id], slug, user.email, now, now)

    _touch_agent(agent, user.email)
    skill = Skill(
        name=body.name,
        description=body.description,
        content=body.content,
        scope="agent",
        agent_slug=slug,
        is_enabled=body.is_enabled,
        created_by=user.email,
    )
    db.add(skill)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.put("/admin/agents/{slug}/skills/{skill_id}", response_model=SkillOut)
async def update_agent_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, skill_id: UUID, body: SkillUpdate):
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))

    if agent is not None and agent.is_published:
        draft = dict(agent.draft_config or {})
        sid = str(skill_id)
        creates = dict(draft.get("skill_creates", {}))

        if sid in creates:
            creates[sid] = {**creates[sid], **body.model_dump(exclude_unset=True)}
            draft["skill_creates"] = creates
            agent.draft_config = draft
            _touch_agent(agent, user.email)
            await db.commit()
            now = datetime.now(timezone.utc)
            return _skill_out_from_body(skill_id, creates[sid], slug, user.email, now, now)

        skill = await db.get(Skill, skill_id)
        if not skill or skill.agent_slug != slug:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")

        edits = dict(draft.get("skill_edits", {}))
        base = edits.get(sid, {
            "name": skill.name, "description": skill.description,
            "content": skill.content, "is_enabled": skill.is_enabled,
        })
        merged = {**base, **body.model_dump(exclude_unset=True)}
        edits[sid] = merged
        draft["skill_edits"] = edits
        remaining_deletes = [d for d in draft.get("skill_deletes", []) if d != sid]
        if remaining_deletes:
            draft["skill_deletes"] = remaining_deletes
        elif "skill_deletes" in draft:
            del draft["skill_deletes"]
        agent.draft_config = draft
        _touch_agent(agent, user.email)
        await db.commit()
        return _skill_out_from_body(skill_id, merged, slug, skill.created_by, skill.created_at, datetime.now(timezone.utc))

    skill = await db.get(Skill, skill_id)
    if not skill or skill.agent_slug != slug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    _touch_agent(agent, user.email)
    changes = body.model_dump(exclude_unset=True)
    if any(key in changes for key in ("name", "description", "content")):
        publish_revision(skill, changes)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(skill, field, value)
    await db.commit()
    await db.refresh(skill)
    await _refresh_runtime(request)
    return skill


@router.delete("/admin/agents/{slug}/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, skill_id: UUID):
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))

    if agent is not None and agent.is_published:
        draft = dict(agent.draft_config or {})
        sid = str(skill_id)
        creates = dict(draft.get("skill_creates", {}))

        if sid in creates:
            del creates[sid]
            draft["skill_creates"] = creates
            agent.draft_config = draft
            _touch_agent(agent, user.email)
            await db.commit()
            return

        skill = await db.get(Skill, skill_id)
        if not skill or skill.agent_slug != slug:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")

        edits = dict(draft.get("skill_edits", {}))
        edits.pop(sid, None)
        if edits:
            draft["skill_edits"] = edits
        elif "skill_edits" in draft:
            del draft["skill_edits"]
        deletes = list(draft.get("skill_deletes", []))
        if sid not in deletes:
            deletes.append(sid)
        draft["skill_deletes"] = deletes
        agent.draft_config = draft
        _touch_agent(agent, user.email)
        await db.commit()
        return

    skill = await db.get(Skill, skill_id)
    if not skill or skill.agent_slug != slug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    _touch_agent(agent, user.email)
    await db.delete(skill)
    await db.commit()
    await _refresh_runtime(request)


@router.post("/admin/agents/{slug}/skills/{skill_id}/toggle", response_model=SkillOut)
async def toggle_agent_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, skill_id: UUID):
    import logging as _log
    _logger = _log.getLogger("app.domains.agents.routers.skills")

    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))

    if agent is not None and agent.is_published:
        draft = dict(agent.draft_config or {})
        sid = str(skill_id)
        creates = dict(draft.get("skill_creates", {}))

        if sid in creates:
            creates[sid] = {**creates[sid], "is_enabled": not creates[sid].get("is_enabled", True)}
            draft["skill_creates"] = creates
            agent.draft_config = draft
            _touch_agent(agent, user.email)
            await db.commit()
            now = datetime.now(timezone.utc)
            return _skill_out_from_body(skill_id, creates[sid], slug, user.email, now, now)

    skill = await db.get(Skill, skill_id)
    if not skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")

    if skill.scope == "agent" and skill.agent_slug != slug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found for this agent")

    if skill.scope == "agent" and agent is not None and agent.is_published:
        draft = dict(agent.draft_config or {})
        sid = str(skill_id)
        edits = dict(draft.get("skill_edits", {}))
        base = edits.get(sid, {
            "name": skill.name, "description": skill.description,
            "content": skill.content, "is_enabled": skill.is_enabled,
        })
        merged = {**base, "is_enabled": not base.get("is_enabled", skill.is_enabled)}
        edits[sid] = merged
        draft["skill_edits"] = edits
        agent.draft_config = draft
        _touch_agent(agent, user.email)
        await db.commit()
        return _skill_out_from_body(skill_id, merged, slug, skill.created_by, skill.created_at, datetime.now(timezone.utc))

    if skill.scope == "shared":
        if agent is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

        if agent.is_published and agent.draft_config and "skill_ids" in agent.draft_config:
            draft_ids = set(agent.draft_config["skill_ids"])
            if str(skill_id) not in draft_ids:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared skill not assigned to this agent")
        else:
            assigned = await db.execute(
                select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == skill_id)
            )
            if not assigned.scalar_one_or_none():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared skill not assigned to this agent")

    skill.is_enabled = not skill.is_enabled
    if skill.scope == "agent":
        _touch_agent(agent, user.email)
    await db.commit()
    await db.refresh(skill)
    _logger.info("SKILL TOGGLE | agent=%s skill=%s scope=%s is_enabled=%s", slug, skill.name, skill.scope, skill.is_enabled)
    await _refresh_runtime(request)
    return skill


@router.post("/admin/agents/{slug}/skills/assign", response_model=SkillOut)
async def assign_shared_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, body: AgentSkillAssign):
    skill = await db.get(Skill, body.skill_id)
    if not skill:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found")
    if skill.scope != "shared":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only shared skills can be assigned")
    skill_snapshot(skill, body.revision)

    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    if agent.is_published:
        current = agent.draft_config.get("skill_ids") if agent.draft_config and "skill_ids" in agent.draft_config else await _get_published_skill_ids(db, slug)
        sid = str(body.skill_id)
        if sid in current:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Skill already assigned")
        new_ids = [*current, sid]
        await _save_draft_skill_ids(db, slug, new_ids, user.email)
        if body.revision is not None:
            agent.draft_config = {**agent.draft_config, "skill_revisions": {**agent.draft_config.get("skill_revisions", {}), sid: body.revision}}
            await db.commit()
    else:
        existing = await db.execute(
            select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == body.skill_id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Skill already assigned")
        _touch_agent(agent, user.email)
        db.add(AgentSkill(agent_slug=slug, skill_id=body.skill_id, revision=body.revision or skill.revision))
        await db.commit()
        await _refresh_runtime(request)
    return skill


@router.put("/admin/agents/{slug}/skills/{skill_id}/revision")
async def pin_skill(slug: str, skill_id: UUID, body: SkillPin, user: AIAdminUser, db: DbSession, request: Request):
    skill = await db.scalar(select(Skill).where(Skill.id == skill_id, Skill.tenant_id == user.tenant_id))
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug, AgentSettings.tenant_id == user.tenant_id))
    if skill is None or agent is None:
        raise HTTPException(404, "Skill or agent not found")
    skill_snapshot(skill, body.revision)
    ids = (agent.draft_config or {}).get("skill_ids") if agent.is_published else None
    ids = ids if ids is not None else await _get_published_skill_ids(db, slug)
    if str(skill_id) not in ids:
        raise HTTPException(404, "Skill is not assigned to this agent")
    if agent.is_published:
        await _save_draft_skill_ids(db, slug, ids, user.email)
        agent.draft_config = {**agent.draft_config, "skill_revisions": {**agent.draft_config["skill_revisions"], str(skill_id): body.revision}}
    else:
        link = await db.scalar(select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == skill_id))
        link.revision = body.revision
    agent.updated_by = user.email
    await db.commit()
    await _refresh_runtime(request)
    return {"skill_id": str(skill_id), "revision": body.revision, "draft": agent.is_published}


@router.delete("/admin/agents/{slug}/skills/{skill_id}/unassign", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_shared_skill(user: AIAdminUser, db: DbSession, request: Request, slug: str, skill_id: UUID):
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    if agent.is_published:
        current = agent.draft_config.get("skill_ids") if agent.draft_config and "skill_ids" in agent.draft_config else await _get_published_skill_ids(db, slug)
        sid = str(skill_id)
        if sid not in current:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not assigned to this agent")
        new_ids = [s for s in current if s != sid]
        await _save_draft_skill_ids(db, slug, new_ids, user.email)
    else:
        result = await db.execute(
            select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == skill_id)
        )
        link = result.scalar_one_or_none()
        if not link:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not assigned to this agent")
        _touch_agent(agent, user.email)
        await db.delete(link)
        await db.commit()
        await _refresh_runtime(request)


@router.post("/admin/agents/{slug}/skills/batch", response_model=list[SkillOut])
async def batch_update_agent_skills(
    user: AIAdminUser, db: DbSession, request: Request, slug: str, body: AgentSkillBatchUpdate
):
    """Batch assign and/or unassign shared skills for an agent. Single graph refresh."""
    import logging as _log
    _logger = _log.getLogger("app.domains.agents.routers.skills")

    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    if agent.is_published:
        current = agent.draft_config.get("skill_ids") if agent.draft_config and "skill_ids" in agent.draft_config else await _get_published_skill_ids(db, slug)
        current_set = set(current)
        for skill_id in body.assign:
            skill = await db.get(Skill, skill_id)
            if skill is None or skill.scope != "shared":
                raise HTTPException(422, "Only available shared skills can be assigned.")
            current_set.add(str(skill_id))
        for skill_id in body.unassign:
            current_set.discard(str(skill_id))
        new_ids = list(current_set)
        await _save_draft_skill_ids(db, slug, new_ids, user.email)
        _logger.info(
            "SKILL BATCH (draft) | agent=%s assigned=%d unassigned=%d",
            slug, len(body.assign), len(body.unassign),
        )
    else:
        for skill_id in body.assign:
            skill = await db.get(Skill, skill_id)
            if skill is None or skill.scope != "shared":
                raise HTTPException(422, "Only available shared skills can be assigned.")
            existing = await db.execute(
                select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == skill_id)
            )
            if not existing.scalar_one_or_none():
                db.add(AgentSkill(agent_slug=slug, skill_id=skill_id, revision=skill.revision))

        for skill_id in body.unassign:
            result = await db.execute(
                select(AgentSkill).where(AgentSkill.agent_slug == slug, AgentSkill.skill_id == skill_id)
            )
            link = result.scalar_one_or_none()
            if link:
                await db.delete(link)

        _touch_agent(agent, user.email)
        await db.commit()
        _logger.info(
            "SKILL BATCH | agent=%s assigned=%d unassigned=%d",
            slug, len(body.assign), len(body.unassign),
        )
        await _refresh_runtime(request)

    return await list_agent_skills(user, db, slug)
