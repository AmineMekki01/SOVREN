"""
Self-serve endpoints for a user's own conversational data export and erasure.
"""
import asyncio
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings as app_settings
from app.core.rate_limit import limiter
from app.core.security import verify_password
from app.models import (
    AgentMemory,
    ChatAttachment,
    Connector,
    Conversation,
    ConversationFolder,
    FeedbackAttachment,
    Message,
    MessageFeedback,
    UploadSettings,
)
from app.domains.chat.schemas import (
    AgentMemoryOut,
    ClearMyDataRequest,
    ConversationDetail,
    ConversationOut,
    MessageFeedbackUserOut,
    MessageOut,
    UserDataExport,
)
from app.domains.usage.services.audit import record_audit
from app.domains.agents.services.memory import delete_memory, delete_user_memory_vectors
from app.domains.connectors.secret_schemas import DEFAULT_S3_REGION
from app.domains.connectors.services.credentials import get_connector_credentials

router = APIRouter(prefix="/users", tags=["users"])
logger = logging.getLogger(__name__)


@router.get("/me/export-data", response_model=UserDataExport)
async def export_my_data(user: CurrentUser, db: DbSession) -> UserDataExport:
    """Export all data associated with the current user."""
    conversations = (
        await db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.created_at.asc())
        )
    ).all()

    conversation_details: list[ConversationDetail] = []
    for convo in conversations:
        messages = (
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == convo.id)
                .order_by(Message.created_at.asc())
                .options(selectinload(Message.attachments))
            )
        ).all()
        conversation_details.append(
            ConversationDetail(
                **ConversationOut.model_validate(convo).model_dump(),
                messages=[MessageOut.model_validate(m) for m in messages],
            )
        )

    memories = (
        await db.scalars(
            select(AgentMemory)
            .where(AgentMemory.user_id == user.id)
            .order_by(AgentMemory.created_at.asc())
        )
    ).all()

    feedback = (
        await db.scalars(
            select(MessageFeedback)
            .where(MessageFeedback.user_id == user.id)
            .order_by(MessageFeedback.created_at.asc())
        )
    ).all()

    return UserDataExport(
        exported_at=datetime.now(UTC),
        conversations=conversation_details,
        memories=[AgentMemoryOut.model_validate(m) for m in memories],
        feedback=[MessageFeedbackUserOut.model_validate(f) for f in feedback],
    )


async def _get_s3_client(db: DbSession):
    """
    Resolve the tenant's configured S3 connector, or None if uploads aren't configured.
    Attachment deletion then just skips the S3 call and removes the row.
    """
    upload_settings = await db.scalar(select(UploadSettings))
    if not upload_settings or not upload_settings.s3_connector_id:
        return None

    connector = await db.scalar(
        select(Connector).where(Connector.id == upload_settings.s3_connector_id)
    )
    if not connector:
        return None

    import boto3

    credentials = get_connector_credentials(connector)
    kwargs = {
        "aws_access_key_id": credentials.get("access_key"),
        "aws_secret_access_key": credentials.get("secret_key"),
        "region_name": credentials.get("region") or DEFAULT_S3_REGION,
    }
    endpoint = credentials.get("endpoint_url")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


@router.delete("/me/data", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(lambda: app_settings.rate_limit_actions)
async def clear_my_data(
    request: Request, body: ClearMyDataRequest, user: CurrentUser, db: DbSession,
) -> None:
    """Permanently erase this user's own conversations, messages, attachments, agent memories, and feedback."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect password")

    s3_client = await _get_s3_client(db)

    chat_attachments = (
        await db.scalars(select(ChatAttachment).where(ChatAttachment.user_id == user.id))
    ).all()
    feedback_attachments = (
        await db.scalars(select(FeedbackAttachment).where(FeedbackAttachment.user_id == user.id))
    ).all()
    for att in list(chat_attachments) + list(feedback_attachments):
        if s3_client:
            try:
                await asyncio.to_thread(
                    s3_client.delete_object, Bucket=att.s3_bucket, Key=att.s3_key
                )
            except Exception:
                pass
        await db.delete(att)

    memories = (
        await db.scalars(select(AgentMemory).where(AgentMemory.user_id == user.id))
    ).all()
    memory_count = len(memories)
    unresolved_vectors = 0
    for memory in memories:
        if not await delete_memory(db, str(memory.id)):
            unresolved_vectors += 1
    if not await delete_user_memory_vectors(str(user.id)):
        unresolved_vectors += 1
    if unresolved_vectors:
        logger.warning(
            "Data erasure left %d unresolved memory-vector deletions for user %s; "
            "reconciliation will retry them",
            unresolved_vectors, user.id,
        )

    feedback_rows = (
        await db.scalars(select(MessageFeedback).where(MessageFeedback.user_id == user.id))
    ).all()
    feedback_count = len(feedback_rows)
    for f in feedback_rows:
        await db.delete(f)

    conversations = (
        await db.scalars(select(Conversation).where(Conversation.user_id == user.id))
    ).all()
    conversation_count = len(conversations)
    conversation_ids = [c.id for c in conversations]
    if conversation_ids:
        # Explicit rather than relying on the FK's ON DELETE CASCADE: this is
        # an erasure guarantee, not a convenience, so it must not depend on
        # a database enforcing a constraint it might not be configured to.
        remaining_messages = (
            await db.scalars(
                select(Message).where(Message.conversation_id.in_(conversation_ids))
            )
        ).all()
        for m in remaining_messages:
            await db.delete(m)
    for convo in conversations:
        await db.delete(convo)

    folders = (
        await db.scalars(select(ConversationFolder).where(ConversationFolder.user_id == user.id))
    ).all()
    for folder in folders:
        await db.delete(folder)

    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="user.data_erasure_self", target_type="user", target_id=str(user.id),
        conversations_deleted=conversation_count,
        memories_deleted=memory_count,
        memory_vectors_unresolved=unresolved_vectors,
        feedback_deleted=feedback_count,
    )
    await db.commit()
