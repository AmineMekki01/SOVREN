"""
Slack integration tasks.

This module provides Celery tasks for handling Slack interactions:
- Slack @mention responses
- Slack command handling
"""

import logging
import re
import uuid

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select

from app.celery_app import celery_app
from app.core.execution_context import (
    flush_usage,
    new_turn_context,
    reset_execution_context,
    set_execution_context,
)
from app.core.errors import ErrorCode
from app.core.tenant_context import get_current_tenant
from app.core.tenant_task import TenantTask
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)
from app.core.tracing import new_langfuse_handler, trace_config, trace_url_from_id
from app.db.celery_session import run_async, tenant_scoped_session
from app.domains.agents.graph.content import as_text
from app.domains.agents.graph.context import resolve_effective_mode
from app.domains.agents.graph.builder import CHAT_AGENT_SLUG, build_graph, clean_citations, extract_mention, get_builtin_chat_spec
from app.domains.agents.runtime.loader import build_graph_config
from app.domains.agents.services.visibility import agent_allowed, agent_visible
from app.domains.chat.services.titles import generate_title
from app.domains.connectors.services.credentials import decrypt_credentials
from app.clients.slack import SlackService
from app.models import AgentSettings, Connector, Conversation, Message, SlackConversation, User

logger = logging.getLogger(__name__)

_MAX_THREAD_MESSAGES = 30
_MAX_THREAD_CHARS = 4000
_SLACK_BYTE_LIMIT = 2800
_MAX_GRAPH_ATTEMPTS = 3

_BOT_MENTION_RE = re.compile(r"^\s*<@[A-Z0-9]+>\s*", re.IGNORECASE)

_STEP_LABELS = {
    "routing": ":thinking_face: Routing to the right agent...",
    "searching": ":mag: Searching...",
    "verifying": ":white_check_mark: Verifying...",
    "thinking": ":brain: Thinking...",
}


@celery_app.task(bind=True, base=TenantTask)
def handle_slack_mention(self, tenant_id: str, connector_id: str, event: dict):
    """Entry point enqueued by the Slack events webhook. `tenant_id` sets the
    tenant context (via TenantTask) before any DB access happens.

    No Celery-level retry here: _handle() already retries the one step
    that's actually likely to be transient (the LLM/graph call, see
    _MAX_GRAPH_ATTEMPTS) in-process. A task-level retry would redeliver the
    whole event and re-run _handle() from the top, duplicating the Slack
    placeholder message and the user's persisted Message row.
    """
    run_async(_handle(connector_id, event))


def _parse_mention(text: str, registry: dict) -> tuple[str | None, str]:
    """Strip the bot's own <@ID> mention and an optional @agent_slug token,
    returning (agent_slug_or_None, remaining_question_text)."""
    stripped = _BOT_MENTION_RE.sub("", text or "", count=1)
    agent_slug = extract_mention(stripped, registry)
    question = stripped
    if agent_slug:
        match = re.search(r"@" + re.escape(agent_slug), stripped, re.IGNORECASE)
        if match:
            question = stripped[: match.start()] + stripped[match.end() :]
    return agent_slug, question.strip()


_TABLE_ROW_RE = re.compile(r"^\|(.+)\|[ \t]*$")
_TABLE_SEP_RE = re.compile(r"^\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?[ \t]*$")


def _bolded(inner: str) -> str:
    """Wrap text in the same placeholder used for **bold**, so anything
    already turned into Slack-bold here (table cells, headers) survives the
    later italic-conversion pass undisturbed."""
    return f"\x00B\x00{inner}\x00E\x00"


def _convert_markdown_tables(text: str) -> str:
    """GFM tables have no Slack equivalent at all (mrkdwn can't render a
    grid) -- turn each row into a "*col:* value" bullet line instead."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        header_match = _TABLE_ROW_RE.match(lines[i].strip())
        if header_match and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            headers = [c.strip() for c in header_match.group(1).split("|")]
            i += 2
            while i < len(lines) and _TABLE_ROW_RE.match(lines[i].strip()):
                cells = [c.strip() for c in _TABLE_ROW_RE.match(lines[i].strip()).group(1).split("|")]
                pairs = [f"{_bolded(h + ':')} {c}" for h, c in zip(headers, cells) if c]
                out.append("• " + "  |  ".join(pairs))
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def _markdown_to_slack_mrkdwn(text: str) -> str:
    """Best-effort conversion of the LLM's standard/GFM Markdown into Slack's
    mrkdwn dialect: **bold** -> *bold*, headers -> bold lines (Slack has no
    header syntax), [text](url) -> <url|text>, and GFM tables (which Slack
    can't render at all) -> bullet lines of "*col:* value"."""
    if not text:
        return text

    text = _convert_markdown_tables(text)
    text = re.sub(r"^#{1,6}[ \t]+(.*)$", lambda m: _bolded(m.group(1)), text, flags=re.MULTILINE)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r"<\2|\1>", text)
    text = re.sub(r"\*\*(.+?)\*\*", lambda m: _bolded(m.group(1)), text, flags=re.DOTALL)
    text = re.sub(r"(?<!\*)\*(?!\*)([^*\n]+?)(?<!\*)\*(?!\*)", r"_\1_", text)
    text = text.replace("\x00B\x00", "*").replace("\x00E\x00", "*")

    text = re.sub(r"^[ \t]*[-*][ \t]+", "• ", text, flags=re.MULTILINE)
    return text


def _chunk_by_byte_limit(text: str, limit: int) -> list[str]:
    """Split on UTF-8 byte length rather than character count, without ever
    cutting a multi-byte character in half."""
    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for ch in text:
        ch_bytes = len(ch.encode("utf-8"))
        if current_bytes + ch_bytes > limit and current:
            chunks.append("".join(current))
            current, current_bytes = [], 0
        current.append(ch)
        current_bytes += ch_bytes
    if current:
        chunks.append("".join(current))
    return chunks or [""]


async def _send_shrinking_on_too_long(send_fn, text: str) -> None:
    """Call send_fn(text); if Slack still rejects it as too long despite our
    own byte-budget chunking (its real limit isn't publicly documented),
    keep halving until it fits rather than losing the message entirely."""
    candidate = text
    while True:
        try:
            await send_fn(candidate)
            return
        except ValueError as exc:
            if "msg_too_long" not in str(exc) or len(candidate) <= 20:
                raise
            candidate = candidate[: len(candidate) // 2]


async def _post_reply(slack: SlackService, channel: str, placeholder_ts: str, thread_ts: str, text: str) -> None:
    """Edit the placeholder with the first chunk; anything past Slack's
    length limit goes out as additional replies in the same thread."""
    chunks = _chunk_by_byte_limit(text, _SLACK_BYTE_LIMIT)
    await _send_shrinking_on_too_long(lambda t: slack.update_message(channel, placeholder_ts, t), chunks[0])
    for chunk in chunks[1:]:
        await _send_shrinking_on_too_long(lambda t: slack.post_message(channel, t, thread_ts=thread_ts), chunk)


async def _build_transcript(slack: SlackService, channel: str, thread_ts: str) -> str:
    """Fetch the Slack thread (everyone's messages, not just the bot's) so the
    agent has the same situational context a person joining the thread would
    see. Capped by message count and total characters."""
    try:
        messages = await slack.get_thread_replies(channel, thread_ts, limit=_MAX_THREAD_MESSAGES)
    except Exception:
        logger.warning("Failed to fetch Slack thread %s/%s", channel, thread_ts, exc_info=True)
        return ""

    names: dict[str, str] = {}
    lines: list[str] = []
    for msg in messages:
        speaker = msg.get("user") or msg.get("bot_id") or "someone"
        if speaker not in names:
            names[speaker] = await slack.get_user_display_name(speaker) if msg.get("user") else "Bot"
        text = (msg.get("text") or "").strip()
        if text:
            lines.append(f"{names[speaker]}: {text}")

    transcript = "\n".join(lines)
    if len(transcript) > _MAX_THREAD_CHARS:
        transcript = transcript[-_MAX_THREAD_CHARS:]
    return transcript


async def _handle(connector_id: str, event: dict) -> None:
    channel = event.get("channel")
    slack_user_id = event.get("user")
    raw_text = event.get("text") or ""
    thread_ts = event.get("thread_ts") or event.get("ts")

    if not channel or not slack_user_id or not thread_ts:
        logger.warning(
            "Slack event missing channel/user/ts (keys=%s)", sorted(event.keys())
        )
        return

    async with tenant_scoped_session() as db:
        connector = await db.get(Connector, uuid.UUID(connector_id))
        if connector is None or connector.secret is None:
            logger.warning("Slack connector %s missing or has no secret", connector_id)
            return
        creds = decrypt_credentials(connector.secret.credentials_encrypted)
        slack = SlackService(bot_token=creds["bot_token"])

        email = await slack.get_user_email(slack_user_id)
        user = await db.scalar(select(User).where(User.email == email)) if email else None
        if user is None:
            await slack.post_message(
                channel,
                f"I couldn't find a platform account for <@{slack_user_id}>"
                + (f" (email: {email})" if email else "")
                + ". Ask your admin to add you as a user first.",
                thread_ts=thread_ts,
            )
            return

        registry, agent_settings_map, workflows = await build_graph_config(db)
        if CHAT_AGENT_SLUG not in registry:
            registry[CHAT_AGENT_SLUG] = get_builtin_chat_spec()

        mention_slug, question = _parse_mention(raw_text, registry)
        agent_slug = mention_slug or CHAT_AGENT_SLUG
        if agent_slug not in registry:
            await slack.post_message(channel, "No agents are configured yet for this workspace.", thread_ts=thread_ts)
            return
        if not question:
            question = "Hello"

        agent_row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
        if not agent_allowed(agent_row, agent_slug, user):
            await slack.post_message(channel, f"You don't have access to agent `{agent_slug}`.", thread_ts=thread_ts)
            return

        link = await db.scalar(
            select(SlackConversation).where(
                SlackConversation.channel_id == channel,
                SlackConversation.thread_ts == thread_ts,
            )
        )
        if link is None:
            conversation = Conversation(user_id=user.id, entry_agent=agent_slug, channel="slack")
            db.add(conversation)
            await db.flush()
            db.add(SlackConversation(channel_id=channel, thread_ts=thread_ts, conversation_id=conversation.id))
        else:
            conversation = await db.get(Conversation, link.conversation_id)
        needs_title = conversation.title is None

        placeholder = await slack.post_message(channel, ":thinking_face: Thinking...", thread_ts=thread_ts)
        placeholder_ts = placeholder["ts"]

        db.add(Message(conversation_id=conversation.id, role="user", content=question))
        await db.commit()

        transcript = await _build_transcript(slack, channel, thread_ts)

        history_result = await db.execute(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.asc())
        )
        prior_messages = history_result.scalars().all()[:-1]
        history_messages: list = []
        for m in prior_messages:
            if m.role == "user":
                history_messages.append(HumanMessage(content=m.content))
            elif m.role == "assistant":
                history_messages.append(AIMessage(content=m.content))

        llm_content = question
        if transcript:
            llm_content = (
                "Additional context: the recent Slack thread this question was asked in "
                "(may include messages from other people, not all directed at you):\n\n"
                f"{transcript}\n\n---\n\nQuestion: {question}"
            )
        history_messages.append(HumanMessage(content=llm_content))

        user_allowed_slugs = [
            row.slug for row in (await db.scalars(select(AgentSettings))).all() if agent_visible(row, user)
        ]

        graph = build_graph(checkpointer=None, agent_registry=registry, agent_settings=agent_settings_map, workflows=workflows)
        message_id = str(uuid.uuid4())
        trace_id = message_id.replace("-", "")
        langfuse_handler = new_langfuse_handler(trace_id=trace_id)
        config = {"configurable": {"thread_id": str(conversation.id)}}
        config = trace_config(
            config, conversation_id=str(conversation.id), user_id=str(user.id), agent_slug=agent_slug,
            handler=langfuse_handler,
        )
        input_state = {
            "messages": history_messages,
            "current_agent": agent_slug,
            "orchestrator_agent": conversation.entry_agent or agent_slug,
            "forced_agent": agent_slug,
            "mode": "auto",
            "step_count": 0,
            "reflection_done": False,
            "_needs_rethink": False,
            "_needs_revision": False,
            "_memory_revised": False,
            "sources": [],
            "user_allowed_slugs": user_allowed_slugs,
            "user_id": str(user.id),
            "user_email": user.email,
            "conversation_id": str(conversation.id),
            "agent_message_id": message_id,
            "trace_id": trace_id,
            "pending_attachments": None,
        }

        turn_ctx = await new_turn_context(
            db=db, tenant_id=get_current_tenant(), channel="slack",
            actor_type="slack", actor_id=slack_user_id, user_id=user.id,
            conversation_id=conversation.id, message_id=message_id,
            agent_slug=agent_slug, trace_id=trace_id,
        )
        ctx_token = set_execution_context(turn_ctx)
        agent_spec = registry[agent_slug]
        credit_check = await check_and_reserve_credit(
            get_current_tenant(),
            estimate_reservation_eur(
                agent_spec.default_model,
                mode=resolve_effective_mode("auto", llm_content),
                web_search_calls=int("web_search" in (agent_spec.tools or [])),
            ),
        )
        if credit_check.hard_blocked:
            await slack.update_message(channel, placeholder_ts, CREDIT_BLOCKED_MESSAGE)
            db.add(Message(
                conversation_id=conversation.id,
                role="assistant",
                content=CREDIT_BLOCKED_MESSAGE,
                agent_id=agent_slug,
                status="blocked",
                error_category=ErrorCode.CREDIT_EXHAUSTED.value,
            ))
            await db.commit()
            await flush_usage()
            reset_execution_context(ctx_token)
            return
        reserved_credit_eur = credit_check.reserved_eur

        assistant_text = ""
        routed_agent = agent_slug
        sources: list[dict] = []
        charts: dict = {}
        agent_slugs = set(registry.keys())
        graph_error: Exception | None = None
        for attempt in range(_MAX_GRAPH_ATTEMPTS):
            assistant_text = ""
            routed_agent = agent_slug
            sources = []
            charts = {}
            last_step_label = None
            graph_error = None
            try:
                async for ev in graph.astream_events(input_state, config, version="v2"):
                    kind = ev.get("event")
                    name = ev.get("name", "")

                    step = None
                    if kind == "on_chain_start" and name == "router":
                        step = "routing"
                    elif kind == "on_chain_start" and name == "tools":
                        step = "searching"
                    elif kind == "on_chain_start" and name == "reflect":
                        step = "verifying"
                    elif kind in ("on_chain_start", "on_chain_stream") and name in agent_slugs:
                        step = "thinking"
                    if step and step != last_step_label:
                        last_step_label = step
                        try:
                            await slack.update_message(channel, placeholder_ts, _STEP_LABELS[step])
                        except Exception:
                            logger.debug("Slack progress update failed", exc_info=True)

                    if kind == "on_chain_end":
                        output = ev.get("data", {}).get("output", {})
                        if isinstance(output, dict):
                            if output.get("current_agent"):
                                routed_agent = output["current_agent"]
                            if output.get("sources"):
                                sources = output["sources"]
                            if output.get("pending_charts"):
                                charts = output["pending_charts"]
                            if output.get("response_text"):
                                assistant_text = clean_citations(as_text(output["response_text"]))
                            if not assistant_text:
                                for msg in reversed(output.get("messages", [])):
                                    msg_type = getattr(msg, "type", None) if not isinstance(msg, dict) else msg.get("type")
                                    if msg_type in ("ai", "assistant"):
                                        content = getattr(msg, "content", None) if not isinstance(msg, dict) else msg.get("content")
                                        text = as_text(content) if content else ""
                                        if text:
                                            assistant_text = clean_citations(text)
                                            break
                break
            except Exception as exc:
                graph_error = exc
                logger.warning(
                    "Slack agent turn attempt %d/%d failed conv=%s agent=%s",
                    attempt + 1, _MAX_GRAPH_ATTEMPTS, conversation.id, agent_slug, exc_info=True,
                )

        if graph_error is not None:
            logger.error(
                "Slack agent turn failed after %d attempts conv=%s agent=%s",
                _MAX_GRAPH_ATTEMPTS, conversation.id, agent_slug, exc_info=graph_error,
            )
            await slack.update_message(channel, placeholder_ts, ":warning: Something went wrong answering that. Please try again.")
            await flush_usage()
            if reserved_credit_eur is not None:
                await release_tenant_credit_reservation(get_current_tenant(), reserved_credit_eur)
            reset_execution_context(ctx_token)
            return

        if not assistant_text:
            assistant_text = "I wasn't able to come up with an answer for that. Could you rephrase?"

        trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None
        reply_text = _markdown_to_slack_mrkdwn(assistant_text)
        if sources:
            source_lines = "\n".join(f"• {s.get('title', 'source')}" for s in sources[:5])
            reply_text = f"{reply_text}\n\n*Sources:*\n{source_lines}"

        message_status = "success"
        try:
            await _post_reply(slack, channel, placeholder_ts, thread_ts, reply_text)
        except Exception:
            logger.warning("Failed to post final Slack answer conv=%s", conversation.id, exc_info=True)
            message_status = "error"
            try:
                await slack.update_message(
                    channel, placeholder_ts,
                    ":warning: I have an answer but couldn't post it here. Please ask again.",
                )
            except Exception:
                logger.warning("Also failed to post the Slack failure notice conv=%s", conversation.id, exc_info=True)

        db.add(Message(
            id=uuid.UUID(message_id),
            conversation_id=conversation.id,
            role="assistant",
            content=assistant_text,
            agent_id=routed_agent,
            citations=sources or None,
            trace_url=trace_url,
            chart_data=charts or None,
            status=message_status,
        ))
        if needs_title:
            try:
                conversation.title = await generate_title(question)
            except Exception:
                logger.warning("Slack title generation failed conv=%s", conversation.id, exc_info=True)
        await db.commit()
        await flush_usage()
        if reserved_credit_eur is not None:
            await release_tenant_credit_reservation(get_current_tenant(), reserved_credit_eur)
        reset_execution_context(ctx_token)
