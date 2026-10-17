import asyncio
import logging
import uuid

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.agents.background import spawn_background
from app.domains.agents.runtime.catalogue import get_entry, is_available
from app.domains.agents.graph.content import as_text
from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model
from app.domains.agents.runtime.requests import require_complete_response, stage_request_options
from app.core.execution_context import (
    CancelToken,
    UsageAccumulator,
    derive_context,
    flush_usage,
    record_usage_from_context,
    reset_execution_context,
    set_execution_context,
)
from app.db.session import tenant_scoped_session
from app.models import Conversation

logger = logging.getLogger(__name__)

_TITLE_PROMPT = (
    "Generate a very short title (3-6 words, no quotes, no trailing period) "
    "summarizing the user's message. Use the same language as the message."
)


def _truncate(text: str, limit: int = 60) -> str:
    """
    Truncate text to a maximum length, adding an ellipsis if needed.
    
    Args:
        text: Text to truncate
        limit: Maximum length of the text
        
    Returns:
        str: Truncated text
    """
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


async def generate_title(first_message: str) -> str:
    """
    Generate a short conversation title from the first user message.
    
    Args:
        first_message: First user message
        
    Returns:
        str: Generated title
    """
    model_id = await resolve_internal_model()
    entry = get_entry(model_id)
    if entry is None or not is_available(entry):
        return _truncate(first_message)

    try:
        llm = get_chat_model(model_id, temperature=0.2)
        messages = [SystemMessage(content=_TITLE_PROMPT), HumanMessage(content=first_message[:2000])]
        options = await stage_request_options(model_id, llm, messages, stage="conversation_title", output_limit=2048)
        response = await llm.ainvoke(messages, **options)
        record_usage_from_context(response, model_id, operation="conversation_title")
        require_complete_response(response)
        title = as_text(response.content).strip().strip('"').strip()
        return _truncate(title) if title else _truncate(first_message)
    except Exception:
        logger.exception("Title generation failed, falling back to truncation")
        return _truncate(first_message)


def start_title_generation(conversation_id: uuid.UUID, first_message: str) -> asyncio.Task[None]:
    """Generate and save a title alongside the answer, without delaying done.

    Detached work keeps the turn's identity but owns its usage writes and
    cancellation token, so stream cleanup cannot wait for or cancel it.
    """
    ctx = derive_context(usage=UsageAccumulator(), cancel=CancelToken())

    async def generate_and_store() -> None:
        token = set_execution_context(ctx)
        try:
            title = await generate_title(first_message)
            async with tenant_scoped_session() as session:
                await session.execute(
                    update(Conversation)
                    .where(
                        Conversation.id == conversation_id,
                        or_(
                            Conversation.title.is_(None),
                            Conversation.title == _truncate(first_message),
                        ),
                    )
                    # A title refinement should not reorder the sidebar.
                    .values(title=title, updated_at=Conversation.updated_at)
                )
                await session.commit()
        except Exception:
            logger.exception("Background title generation failed for conv=%s", conversation_id)
        finally:
            try:
                await flush_usage()
            finally:
                reset_execution_context(token)

    return spawn_background(generate_and_store())


async def ensure_conversation_title(
    session: AsyncSession, conversation_id: uuid.UUID, first_message: str,
) -> str | None:
    """Use a generated title if ready, otherwise persist an immediate fallback.

    The conditional update preserves concurrent title generation and manual
    renames. The caller commits this with the assistant message.
    """
    await session.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id, Conversation.title.is_(None))
        .values(title=_truncate(first_message), updated_at=Conversation.updated_at)
    )
    return await session.scalar(select(Conversation.title).where(Conversation.id == conversation_id))
