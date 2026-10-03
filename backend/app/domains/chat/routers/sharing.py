"""Conversation sharing: fork a copy of one of your conversations into a
teammate's account so they can continue it as their own.

The fork is a one-shot deep copy -- the recipient gets a brand-new
conversation (and therefore a brand-new LangGraph checkpoint thread, since
`conversation_id` is the checkpointer key) preloaded with every message and
attachment the original had at share time. After that the two are fully
independent: the recipient's additions are their own, and the original is
untouched. Provenance columns on the forked conversation record who shared
it and from what original, so the UI can badge "Shared by X" and draw a
divider at the fork point (everything at/above the divider is the shared
base, everything below is the recipient's drift).
"""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession
from app.domains.chat.routers.conversations import get_owned_conversation
from app.domains.chat.schemas import (
    ConversationOut,
    ConversationShareOut,
    ShareConversationRequest,
    ShareableUserOut,
)
from app.models import ChatAttachment, Conversation, Message, Notification, User

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _display_name(u: User) -> str:
    parts = [p for p in (u.first_name, u.last_name) if p]
    return " ".join(parts) if parts else u.email


@router.get("/shareable-users", response_model=list[ShareableUserOut])
async def list_shareable_users(user: CurrentUser, db: DbSession) -> list[ShareableUserOut]:
    """Teammates the current user can share with: active users in this tenant
    except themselves. RLS already confines the query to the current tenant."""
    rows = (
        await db.scalars(
            select(User)
            .where(User.is_active.is_(True), User.id != user.id)
            .order_by(User.email)
        )
    ).all()
    return [ShareableUserOut.model_validate(r) for r in rows]


@router.post(
    "/{conversation_id}/share",
    response_model=list[ConversationShareOut],
    status_code=status.HTTP_201_CREATED,
)
async def share_conversation(
    conversation_id: uuid.UUID,
    body: ShareConversationRequest,
    user: CurrentUser,
    db: DbSession,
) -> list[ConversationShareOut]:
    """Fork this conversation into each recipient's account as their own copy.

    Each recipient gets an independent conversation with all messages and
    attachments copied (attachments re-reference the same immutable S3
    objects -- no byte copy) and a notification linking them to the fork.
    The original is never modified.
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    recipient_ids = list(dict.fromkeys(body.recipient_user_ids))
    recipients = (
        await db.scalars(
            select(User).where(
                User.id.in_(recipient_ids),
                User.is_active.is_(True),
                User.id != user.id,
            )
        )
    ).all()
    if len(recipients) != len(recipient_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more recipients are invalid, inactive, or not in your tenant.",
        )

    messages = (
        await db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.asc())
            .options(selectinload(Message.attachments))
        )
    ).all()
    base_count = len(messages)
    sharer_name = _display_name(user)
    shared_at = datetime.now(UTC)
    title = conversation.title
    shares: list[ConversationShareOut] = []

    for recipient in recipients:
        fork = Conversation(
            user_id=recipient.id,
            title=title,
            entry_agent=conversation.entry_agent,
            history_summary=conversation.history_summary,
            history_summary_message_count=conversation.history_summary_message_count,
            history_summary_fold_count=conversation.history_summary_fold_count,
            shared_from_conversation_id=conversation.id,
            shared_by_user_id=user.id,
            shared_at=shared_at,
            shared_base_message_count=base_count,
        )
        db.add(fork)
        await db.flush()

        old_to_new: dict[uuid.UUID, uuid.UUID] = {}
        for m in messages:
            new_msg_id = uuid.uuid4()
            old_to_new[m.id] = new_msg_id
            db.add(Message(
                id=new_msg_id,
                conversation_id=fork.id,
                role=m.role,
                status=m.status,
                error_category=m.error_category,
                content=m.content,
                agent_id=m.agent_id,
                agent_type=m.agent_type,
                citations=m.citations,
                tool_calls_log=m.tool_calls_log,
                workflow_runs=m.workflow_runs,
                trace_url=m.trace_url,
                chart_data=m.chart_data,
                pending_question=m.pending_question,
                contract_review=m.contract_review,
                created_at=m.created_at,
            ))

        await db.flush()

        for m in messages:
            for att in m.attachments:
                db.add(ChatAttachment(
                    conversation_id=fork.id,
                    message_id=old_to_new.get(m.id),
                    user_id=recipient.id,
                    filename=att.filename,
                    mime_type=att.mime_type,
                    file_size=att.file_size,
                    s3_bucket=att.s3_bucket,
                    s3_key=att.s3_key,
                    extracted_text=att.extracted_text,
                    retention_until=att.retention_until,
                    created_at=att.created_at,
                ))

        db.add(Notification(
            tenant_id=recipient.tenant_id,
            user_id=recipient.id,
            category="user",
            type="conversation_shared",
            action="conversation",
            title=f"{sharer_name} shared a conversation with you",
            body=title or "Untitled conversation",
            conversation_id=fork.id,
        ))

        shares.append(ConversationShareOut(
            forked_conversation_id=fork.id,
            original_conversation_id=conversation.id,
            recipient_user_id=recipient.id,
            recipient_email=recipient.email,
            recipient_name=_display_name(recipient),
            title=title,
            shared_at=shared_at,
        ))

    await db.commit()
    return shares


@router.get("/shared-with-me", response_model=list[ConversationOut])
async def list_shared_with_me(user: CurrentUser, db: DbSession) -> list[ConversationOut]:
    """Conversations forked into my account by someone else, newest first."""
    rows = (
        await db.scalars(
            select(Conversation)
            .where(
                Conversation.user_id == user.id,
                Conversation.shared_by_user_id.is_not(None),
            )
            .order_by(Conversation.shared_at.desc())
        )
    ).all()
    return [ConversationOut.model_validate(c) for c in rows]


@router.get("/shared-by-me", response_model=list[ConversationShareOut])
async def list_shared_by_me(user: CurrentUser, db: DbSession) -> list[ConversationShareOut]:
    """Conversations I forked out to teammates. Joins the forked conversation
    back to its recipient to give the sharer a single recipient list (the
    chosen v1 view -- no drift info)."""
    result = await db.execute(
        select(Conversation, User)
        .join(User, User.id == Conversation.user_id)
        .where(Conversation.shared_by_user_id == user.id)
        .order_by(Conversation.shared_at.desc())
    )
    return [
        ConversationShareOut(
            forked_conversation_id=fork.id,
            original_conversation_id=fork.shared_from_conversation_id,
            recipient_user_id=recipient.id,
            recipient_email=recipient.email,
            recipient_name=_display_name(recipient),
            title=fork.title,
            shared_at=fork.shared_at,
        )
        for fork, recipient in result.all()
    ]
