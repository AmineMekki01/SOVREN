"""Rolling summary of conversation history that has aged out of the model's
verbatim context window.

`trim_history` (app/agents/context.py) keeps only the most recent messages
that fit the token budget and silently drops everything before that. Two
problems follow: a long conversation costs up to the whole history budget on
EVERY turn (measured: up to ~144k tokens/turn on a 262k-window model, ~10 EUR
per 50-turn conversation), and once older messages fall out of the window
they are gone -- the agent forgets the start of a long conversation.

This folds displaced messages into a running summary instead of discarding
them, so a long conversation gets both cheaper AND more coherent than doing
nothing. It runs on the tenant's included default model (never premium, so
it never touches the per-seat allowance) and fails open: any error leaves the
previous summary in place rather than breaking the chat turn or losing
already-captured history.

Incremental, not full-history, per fold: each fold summarizes the previous
summary plus only the newly displaced messages. Summarizing the whole
conversation on every fold would reproduce, inside this service, the exact
cost-grows-with-length problem it exists to fix. The tradeoff is drift --
summarizing a summary of a summary loses fidelity over many folds -- so every
FULL_REBUILD_EVERYth fold rebuilds from the complete prefix instead.
"""

import logging
import uuid

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from sqlalchemy import select, update

from app.domains.agents.graph.content import as_text
from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model
from app.core.execution_context import record_usage_from_context
from app.db.session import tenant_scoped_session
from app.models import Conversation

logger = logging.getLogger(__name__)

FULL_REBUILD_EVERY = 10

_FOLD_PROMPT = (
    "You maintain a running summary of an ongoing conversation for another AI "
    "agent to use as context. Update the existing summary with the new "
    "messages below. Preserve facts, decisions, names, and open questions. "
    "Be concise, a few sentences, not a transcript. Write in the same "
    "language as the conversation."
)

_REBUILD_PROMPT = (
    "You maintain a running summary of an ongoing conversation for another AI "
    "agent to use as context. Summarize the conversation below from scratch. "
    "Preserve facts, decisions, names, and open questions. Be concise, a "
    "few sentences, not a transcript. Write in the same language as the "
    "conversation."
)


def _format(messages: list[BaseMessage]) -> str:
    lines = []
    for m in messages:
        role = "User" if getattr(m, "type", None) == "human" else "Assistant"
        text = as_text(getattr(m, "content", ""))
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)


async def _summarize(system_prompt: str, body: str) -> str:
    model = await resolve_internal_model()
    llm = get_chat_model(model, temperature=0.0)
    response = await llm.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=body)]
    )
    record_usage_from_context(response, model, operation="history_summary")
    return as_text(getattr(response, "content", response)).strip()


async def maintain_history_summary(
    conversation_id: uuid.UUID,
    all_messages: list[BaseMessage],
    recent_messages: list[BaseMessage],
) -> str | None:
    """Fold any messages that fell out of the recent verbatim window into the
    conversation's rolling summary, and return the current summary text.

    Returns None when there is nothing to summarize yet (the whole
    conversation still fits in the recent window) -- the common case, and
    free: no DB write, no LLM call.

    Args:
        conversation_id: which conversation's summary to maintain.
        all_messages: the full message history for this conversation, in
            order (LangGraph's checkpointed state, which only ever appends).
        recent_messages: the tail of all_messages that trim_history decided
            fits the current token budget and will be sent verbatim.
    """
    cutoff = len(all_messages) - len(recent_messages)
    if cutoff <= 0:
        return None

    previous_summary: str | None = None
    try:
        async with tenant_scoped_session() as session:
            convo = await session.get(Conversation, conversation_id)
            if convo is None:
                return None
            previous_summary = convo.history_summary

            if cutoff <= convo.history_summary_message_count:
                return previous_summary

            previous_count = convo.history_summary_message_count
            previous_fold_count = convo.history_summary_fold_count

        # Release the read transaction/connection before the provider call.
        fold_count = previous_fold_count + 1
        if fold_count % FULL_REBUILD_EVERY == 0:
            summary = await _summarize(_REBUILD_PROMPT, _format(all_messages[:cutoff]))
        else:
            delta = _format(all_messages[previous_count:cutoff])
            prior = previous_summary or "(none yet)"
            summary = await _summarize(
                _FOLD_PROMPT, f"Existing summary:\n{prior}\n\nNew messages:\n{delta}"
            )

        if not summary:
            return previous_summary

        async with tenant_scoped_session() as session:
            result = await session.execute(
                update(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.history_summary_message_count == previous_count,
                    Conversation.history_summary_fold_count == previous_fold_count,
                )
                .values(
                    history_summary=summary,
                    history_summary_message_count=cutoff,
                    history_summary_fold_count=fold_count,
                    updated_at=Conversation.updated_at,
                )
            )
            if not result.rowcount:
                # A concurrent fold won. Never replace it with our stale draft.
                return await session.scalar(
                    select(Conversation.history_summary).where(Conversation.id == conversation_id)
                )
            await session.commit()
            return summary
    except Exception:
        logger.warning(
            "History summary fold failed for conversation=%s; continuing without it",
            conversation_id, exc_info=True,
        )
        return previous_summary
