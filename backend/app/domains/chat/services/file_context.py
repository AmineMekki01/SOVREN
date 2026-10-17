"""Bounded reads of conversation/project uploads under current ownership.

The manifest contains metadata only. Every read rechecks tenant, owner, current
project membership and retention; a checkpoint's old file IDs grant no access.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import case, func, or_, select

from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.models import ChatAttachment, Conversation, ConversationFolder

FILE_COLUMNS = (
    ChatAttachment.id,
    ChatAttachment.project_id,
    ChatAttachment.filename,
    ChatAttachment.mime_type,
    ChatAttachment.file_size,
    ChatAttachment.s3_bucket,
    ChatAttachment.s3_key,
    ChatAttachment.extraction_status,
    ChatAttachment.retention_until,
)


def active_files():
    return or_(
        ChatAttachment.retention_until.is_(None), ChatAttachment.retention_until > datetime.now(UTC)
    )


async def conversation_files(db, conversation):
    return list(
        (
            await db.execute(
                select(*FILE_COLUMNS)
                .where(
                    ChatAttachment.conversation_id == conversation.id,
                    ChatAttachment.user_id == conversation.user_id,
                    ChatAttachment.tenant_id == conversation.tenant_id,
                    active_files(),
                )
                .order_by(ChatAttachment.created_at.asc(), ChatAttachment.id.asc())
            )
        ).all()
    )


def file_manifest(attachments) -> list[dict]:
    return [
        {
            "id": str(item.id),
            "filename": item.filename,
            "mime_type": item.mime_type,
            "status": item.extraction_status or "ready",
            "size_bytes": item.file_size,
        }
        for item in attachments
    ]


async def _scope(db, state):
    tenant = get_current_tenant()
    try:
        owner = uuid.UUID(str(state.get("user_id")))
        conversation_id = uuid.UUID(str(state.get("conversation_id")))
    except (ValueError, TypeError):
        return None
    if tenant is None:
        return None
    conv = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == owner,
            Conversation.tenant_id == tenant,
        )
    )
    if conv is None:
        return None
    project_id = None
    if conv.project_id:
        project_id = await db.scalar(
            select(ConversationFolder.id).where(
                ConversationFolder.id == conv.project_id,
                ConversationFolder.user_id == owner,
                ConversationFolder.tenant_id == tenant,
                ConversationFolder.is_project.is_(True),
            )
        )
    locations = [ChatAttachment.conversation_id == conv.id]
    if project_id:
        locations.append(ChatAttachment.project_id == project_id)
    # Restrict to this turn's manifest too: newly uploaded files need a new
    # request, and arbitrary accessible-but-unselected IDs cannot be read.
    ids = []
    for item in state.get("file_manifest") or []:
        try:
            ids.append(uuid.UUID(item["id"]))
        except (KeyError, ValueError, TypeError):
            continue
    return (
        ChatAttachment.user_id == owner,
        ChatAttachment.tenant_id == tenant,
        or_(*locations),
        ChatAttachment.id.in_(ids),
        active_files(),
        or_(
            ChatAttachment.extraction_status == "ready", ChatAttachment.extraction_status.is_(None)
        ),
    )


async def authorized_spreadsheets(state, attachments: list[dict]) -> list[dict]:
    """Return fresh storage identities; never trust checkpointed bucket/key values."""
    async with tenant_scoped_session() as db:
        scope = await _scope(db, state)
        if scope is None:
            return []
        rows = (await db.execute(select(*FILE_COLUMNS).where(*scope))).all()
    by_id = {str(row.id): row for row in rows}
    return [
        {
            "id": str(row.id),
            "filename": row.filename,
            "s3_bucket": row.s3_bucket,
            "s3_key": row.s3_key,
            "retention_until": row.retention_until.isoformat() if row.retention_until else None,
        }
        for att in attachments
        if (row := by_id.get(att.get("id"))) is not None
    ]


async def read_file(state, file_id: str, start_char: int = 0, max_chars: int = 8000) -> dict:
    try:
        identity = uuid.UUID(file_id)
        start = max(0, int(start_char))
        size = min(12000, max(1, int(max_chars)))
    except (ValueError, TypeError):
        return {"error": "Invalid file ID or section range."}
    async with tenant_scoped_session() as db:
        scope = await _scope(db, state)
        row = (
            await db.execute(
                select(
                    ChatAttachment.id,
                    ChatAttachment.filename,
                    ChatAttachment.project_id,
                    func.length(ChatAttachment.extracted_text).label("total_chars"),
                    func.substr(ChatAttachment.extracted_text, start + 1, size).label("text"),
                ).where(*scope, ChatAttachment.id == identity)
            )
            if scope is not None
            else None
        )
        item = row.first() if row is not None else None
    if item is None:
        return {"error": "File unavailable, expired, or outside this conversation/project."}
    return _section(item, start, item.text or "")


def _section(item, start, text):
    end = start + len(text)
    return {
        "file_id": str(item.id),
        "filename": item.filename,
        "project_id": str(item.project_id) if item.project_id else None,
        "start_char": start,
        "end_char": end,
        "total_chars": item.total_chars or 0,
        "has_more": end < (item.total_chars or 0),
        "text": text,
    }


async def search_files(state, query: str, file_id: str | None = None) -> dict:
    needle = str(query).strip()[:200]
    if not needle:
        return {"error": "Supply a search phrase, or use read_file_section to read from the start."}
    try:
        identity = uuid.UUID(file_id) if file_id else None
    except (ValueError, TypeError):
        return {"error": "Invalid file ID."}
    async with tenant_scoped_session() as db:
        scope = await _scope(db, state)
        if scope is None:
            return {"matches": []}
        locate = func.instr if db.bind.dialect.name == "sqlite" else func.strpos
        position = locate(func.lower(ChatAttachment.extracted_text), needle.lower())
        start = case((position > 301, position - 300), else_=1)
        stmt = select(
            ChatAttachment.id,
            ChatAttachment.filename,
            ChatAttachment.project_id,
            func.length(ChatAttachment.extracted_text).label("total_chars"),
            start.label("start"),
            func.substr(ChatAttachment.extracted_text, start, 1800).label("text"),
        ).where(*scope, position > 0)
        if identity:
            stmt = stmt.where(ChatAttachment.id == identity)
        rows = (await db.execute(stmt.order_by(ChatAttachment.id).limit(5))).all()
    return {
        "matches": [_section(item, item.start - 1, item.text) for item in rows],
        "note": "Literal phrase search, up to 5 files. Try narrower terms or read sections for complete coverage.",
    }
