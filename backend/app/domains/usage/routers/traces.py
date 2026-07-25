"""Admin-facing, tenant-scoped access to a single message's Langfuse trace."""

import uuid

from fastapi import APIRouter, HTTPException, status

from app.api.deps import AIAdminUser, DbSession
from app.models.message import Message
from app.domains.usage.schemas import TraceDetailOut
from app.domains.usage.services.langfuse_admin import get_trace_detail

router = APIRouter(prefix="/admin/messages", tags=["admin"])


def _extract_trace_id(trace_url: str) -> str | None:
    """Message.trace_url stores the full Langfuse browser URL; Langfuse's API
    takes the bare trace id, which is the trailing /trace/<id> path segment."""
    parts = trace_url.rstrip("/").split("/trace/")
    return parts[1] if len(parts) == 2 and parts[1] else None


@router.get("/{message_id}/trace", response_model=TraceDetailOut)
async def get_message_trace(message_id: uuid.UUID, user: AIAdminUser, db: DbSession) -> TraceDetailOut:
    message = await db.get(Message, message_id)
    if message is None or not message.trace_url:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No trace available for this message")

    trace_id = _extract_trace_id(message.trace_url)
    if trace_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No trace available for this message")

    detail = get_trace_detail(trace_id, user.tenant_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trace not found or no longer available")

    detail.conversation_id = message.conversation_id
    detail.agent_id = message.agent_id
    return detail
