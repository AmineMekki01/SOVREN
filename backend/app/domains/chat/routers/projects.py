"""Private project workspaces, reference files and inspectable cross-chat memory."""

import asyncio
import uuid

from fastapi import APIRouter, HTTPException, Request, UploadFile, Query
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import defer, lazyload
from datetime import datetime, timezone

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.rate_limit import limiter
from app.domains.chat.routers.uploads import store_upload
from app.domains.chat.schemas import (
    ProjectFileOut,
    ProjectCreate,
    ProjectMemoryOut,
    ProjectMemoryWrite,
    ProjectOut,
    ProjectUpdate,
)
from app.domains.chat.services.projects import (
    get_owned_project,
    list_project_memories,
    resolve_memory,
)
from app.models import ChatAttachment, Conversation, ConversationFolder, ProjectMemory

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: CurrentUser, db: DbSession):
    rows = await db.scalars(
        select(ConversationFolder)
        .options(lazyload(ConversationFolder.conversations))
        .where(
            ConversationFolder.user_id == user.id,
            ConversationFolder.tenant_id == user.tenant_id,
            ConversationFolder.is_project.is_(True),
        )
        .order_by(ConversationFolder.updated_at.desc())
    )
    return [ProjectOut.model_validate(row) for row in rows]


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectCreate, user: CurrentUser, db: DbSession):
    project = ConversationFolder(user_id=user.id, is_project=True, **body.model_dump())
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return ProjectOut.model_validate(project)


@router.post("/from-folder/{folder_id}", response_model=ProjectOut)
async def convert_folder(
    folder_id: uuid.UUID, body: ProjectCreate, user: CurrentUser, db: DbSession
):
    folder = await db.scalar(
        select(ConversationFolder)
        .where(
            ConversationFolder.id == folder_id,
            ConversationFolder.user_id == user.id,
            ConversationFolder.tenant_id == user.tenant_id,
        )
        .with_for_update()
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    if folder.project_id is not None:
        raise HTTPException(
            status_code=409,
            detail="A folder inside a project cannot be converted into another project",
        )
    if folder.is_project:
        raise HTTPException(status_code=409, detail="Folder is already a project")
    for key, value in body.model_dump().items():
        setattr(folder, key, value)
    folder.is_project = True
    await db.execute(
        update(Conversation)
        .where(Conversation.folder_id == folder.id)
        .values(project_id=folder.id, folder_id=None)
    )
    await db.commit()
    await db.refresh(folder)
    return ProjectOut.model_validate(folder)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return ProjectOut.model_validate(
        await get_owned_project(db, project_id, user.id, user.tenant_id)
    )


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, user: CurrentUser, db: DbSession
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(project, key, value)
    await db.commit()
    await db.refresh(project)
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, user: CurrentUser, db: DbSession):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    # Folder FK SET NULL preserves conversations. Project-owned references and memory
    # cascade; customer-owned S3 objects follow the application's existing retention policy.
    # Explicit project deletion preserves transcripts; folder deletion alone never changes context.
    await db.execute(
        update(Conversation)
        .where(Conversation.project_id == project.id)
        .values(project_id=None, folder_id=None)
    )
    await db.execute(delete(ConversationFolder).where(ConversationFolder.project_id == project.id))
    await db.delete(project)
    await db.commit()


@router.get("/{project_id}/files", response_model=list[ProjectFileOut])
async def list_files(project_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    rows = await db.scalars(
        select(ChatAttachment)
        .options(defer(ChatAttachment.extracted_text))
        .where(
            ChatAttachment.project_id == project_id,
            ChatAttachment.user_id == user.id,
            ChatAttachment.tenant_id == user.tenant_id,
            or_(
                ChatAttachment.retention_until.is_(None),
                ChatAttachment.retention_until > datetime.now(timezone.utc),
            ),
        )
        .order_by(ChatAttachment.created_at.desc())
    )
    return [ProjectFileOut.model_validate(row) for row in rows]


@router.post("/{project_id}/files", response_model=ProjectFileOut, status_code=201)
@limiter.limit(lambda: settings.rate_limit_actions)
async def upload_file(
    request: Request, project_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DbSession
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    await db.execute(
        select(ConversationFolder.id).where(ConversationFolder.id == project.id).with_for_update()
    )
    count = await db.scalar(
        select(func.count())
        .select_from(ChatAttachment)
        .where(ChatAttachment.project_id == project_id)
    )
    if count >= 50:
        raise HTTPException(
            status_code=409, detail="A project can contain up to 50 reference files"
        )
    return await store_upload(file, user, db, project=project)


async def owned_file(db, project_id, file_id, user):
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    attachment = await db.scalar(
        select(ChatAttachment).where(
            ChatAttachment.id == file_id,
            ChatAttachment.project_id == project_id,
            ChatAttachment.user_id == user.id,
            ChatAttachment.tenant_id == user.tenant_id,
            or_(
                ChatAttachment.retention_until.is_(None),
                ChatAttachment.retention_until > datetime.now(timezone.utc),
            ),
        )
    )
    if attachment is None:
        raise HTTPException(status_code=404, detail="Project file not found")
    return attachment


@router.get("/{project_id}/files/{file_id}", response_model=ProjectFileOut)
async def get_file(project_id: uuid.UUID, file_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return ProjectFileOut.model_validate(await owned_file(db, project_id, file_id, user))


@router.delete("/{project_id}/files/{file_id}", status_code=204)
async def remove_file(project_id: uuid.UUID, file_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await db.delete(await owned_file(db, project_id, file_id, user))
    await db.commit()


@router.get("/{project_id}/files/{file_id}/download")
async def download_file(
    project_id: uuid.UUID, file_id: uuid.UUID, user: CurrentUser, db: DbSession
):
    from urllib.parse import urlsplit
    from app.domains.connectors.services.s3_client import build_s3_client

    attachment = await owned_file(db, project_id, file_id, user)
    client = await build_s3_client(db)
    if client is None:
        raise HTTPException(status_code=503, detail="Project storage is unavailable")
    url = await asyncio.to_thread(
        client.generate_presigned_url,
        "get_object",
        Params={
            "Bucket": attachment.s3_bucket,
            "Key": attachment.s3_key,
        },
        ExpiresIn=300,
    )
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or any(c in url for c in "\r\n\t")
    ):
        raise HTTPException(status_code=503, detail="Project storage returned an invalid link")
    return JSONResponse(
        {"url": url}, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    )


@router.get("/{project_id}/memory", response_model=list[ProjectMemoryOut])
async def list_memory(
    project_id: uuid.UUID, user: CurrentUser, db: DbSession, q: str = Query("", max_length=200)
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    return await list_project_memories(db, project, query=q, limit=188)


@router.post("/{project_id}/memory", response_model=ProjectMemoryOut, status_code=201)
async def add_memory(
    project_id: uuid.UUID, body: ProjectMemoryWrite, user: CurrentUser, db: DbSession
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    await db.execute(
        select(ConversationFolder.id).where(ConversationFolder.id == project.id).with_for_update()
    )
    count = await db.scalar(
        select(func.count())
        .select_from(ProjectMemory)
        .where(ProjectMemory.project_id == project.id, ProjectMemory.source_message_id.is_(None))
    )
    if count >= 100:
        raise HTTPException(status_code=409, detail="A project can contain up to 100 curated facts")
    memory = ProjectMemory(project_id=project.id, user_id=user.id, content=body.content)
    db.add(memory)
    await db.commit()
    await db.refresh(memory)
    return ProjectMemoryOut(
        id=memory.id, content=memory.content, edited=True, created_at=memory.created_at
    )


@router.put("/{project_id}/memory/{memory_id}", status_code=204)
async def edit_memory(
    project_id: uuid.UUID,
    memory_id: uuid.UUID,
    body: ProjectMemoryWrite,
    user: CurrentUser,
    db: DbSession,
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    override, source = await resolve_memory(db, project, memory_id)
    if override is None:
        override = ProjectMemory(
            project_id=project.id, id=memory_id, user_id=user.id, source_message_id=source.id
        )
        db.add(override)
    override.content = body.content
    override.excluded = False
    await db.commit()


@router.delete("/{project_id}/memory/{memory_id}", status_code=204)
async def remove_memory(
    project_id: uuid.UUID, memory_id: uuid.UUID, user: CurrentUser, db: DbSession
):
    project = await get_owned_project(db, project_id, user.id, user.tenant_id)
    override, source = await resolve_memory(db, project, memory_id)
    if source is None:
        await db.delete(override)
    else:
        if override is None:
            override = ProjectMemory(
                project_id=project.id,
                id=memory_id,
                user_id=user.id,
                source_message_id=source.id,
                content="",
            )
            db.add(override)
        override.excluded = True
    await db.commit()
