"""Durable coding-runtime state in Postgres, scoped by tenant RLS."""
from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import func, select

from app.db.session import tenant_scoped_session
from app.domains.coding.runtime.types import (
    CodingSession, Message, Role, RuntimeEvent, ToolCall,
)
from app.models.coding_workspace import CodingRuntimeEvent, CodingRuntimeSession


def _dump(session: CodingSession) -> dict:
    value = asdict(session)
    for message in value["messages"]:
        message["role"] = str(message["role"])
        message["tool_calls"] = [
            {"id": call["id"], "name": call["name"], "arguments": dict(call["arguments"])}
            for call in message["tool_calls"]
        ]
    return value


def _load(row: CodingRuntimeSession) -> CodingSession:
    value = dict(row.state or {})
    messages = [
        Message(
            role=Role(message.get("role", "user")),
            content=str(message.get("content") or ""),
            tool_calls=tuple(
                ToolCall(str(call.get("id") or ""), str(call.get("name") or ""),
                         dict(call.get("arguments") or {}))
                for call in message.get("tool_calls") or []
            ),
            tool_call_id=message.get("tool_call_id"),
            name=message.get("name"),
            metadata=message.get("metadata") or {},
        )
        for message in value.get("messages") or []
    ]
    return CodingSession(
        id=str(row.id),
        repository=value.get("repository") or "",
        model=row.model_id,
        reasoning_level=row.reasoning_level,
        messages=messages,
        step_count=int(value.get("step_count") or 0),
        max_steps=int(value.get("max_steps") or 40),
        max_input_tokens=value.get("max_input_tokens"),
        metadata={**value.get("metadata", {}), "workspace_id": str(row.workspace_id),
                  "conversation_id": str(row.conversation_id), "agent_slug": row.agent_slug,
                  "user_id": str(row.user_id)},
    )


class PostgresSessionStore:
    """One session per conversation; append-only events for resume/audit."""

    async def create(self, session: CodingSession, *, tenant_id, user_id, conversation_id, workspace_id,
                     agent_slug: str) -> CodingSession:
        async with tenant_scoped_session() as db:
            row = CodingRuntimeSession(
                tenant_id=uuid.UUID(str(tenant_id)),
                user_id=uuid.UUID(str(user_id)),
                conversation_id=uuid.UUID(str(conversation_id)),
                workspace_id=uuid.UUID(str(workspace_id)),
                agent_slug=agent_slug,
                model_id=session.model,
                reasoning_level=session.reasoning_level,
                workflow=str(session.metadata.get("workflow") or "auto"),
                status="active",
                state=_dump(session),
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return _load(row)

    async def load_by_conversation(self, conversation_id) -> CodingSession | None:
        try:
            key = uuid.UUID(str(conversation_id))
        except ValueError:
            return None
        async with tenant_scoped_session() as db:
            row = await db.scalar(select(CodingRuntimeSession).where(
                CodingRuntimeSession.conversation_id == key
            ))
            return _load(row) if row else None

    async def load(self, session_id: str) -> CodingSession | None:
        try:
            key = uuid.UUID(str(session_id))
        except ValueError:
            return None
        async with tenant_scoped_session() as db:
            row = await db.get(CodingRuntimeSession, key)
            return _load(row) if row else None

    async def save(self, session: CodingSession) -> None:
        try:
            key = uuid.UUID(str(session.id))
        except ValueError:
            return
        async with tenant_scoped_session() as db:
            row = await db.get(CodingRuntimeSession, key)
            if row is None:
                return
            row.state = _dump(session)
            row.status = "active"
            row.model_id = session.model
            row.reasoning_level = session.reasoning_level
            await db.commit()

    async def append_event(self, session_id: str, event: RuntimeEvent) -> None:
        try:
            key = uuid.UUID(str(session_id))
        except ValueError:
            return
        async with tenant_scoped_session() as db:
            row = await db.get(CodingRuntimeSession, key)
            if row is None:
                return
            seq = (await db.scalar(
                select(func.coalesce(func.max(CodingRuntimeEvent.seq), 0)).where(
                    CodingRuntimeEvent.session_id == key
                )
            )) + 1
            db.add(CodingRuntimeEvent(
                tenant_id=row.tenant_id, session_id=key, seq=int(seq),
                kind=event.kind, payload=dict(event.payload),
            ))
            await db.commit()

    async def events(self, session_id: str) -> list[RuntimeEvent]:
        try:
            key = uuid.UUID(str(session_id))
        except ValueError:
            return []
        async with tenant_scoped_session() as db:
            rows = (await db.scalars(
                select(CodingRuntimeEvent).where(CodingRuntimeEvent.session_id == key)
                .order_by(CodingRuntimeEvent.seq)
            )).all()
            return [RuntimeEvent(row.kind, row.payload or {}) for row in rows]
