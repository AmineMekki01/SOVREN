import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    """One audit entry, returned to the reporting tenant's own admins."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_email: str
    action: str
    target_type: str
    target_id: str | None
    extra: dict[str, Any] | None
    created_at: datetime
class TraceObservationOut(BaseModel):
    """One step (LLM call, tool call, etc.) within a trace."""

    id: str
    type: str
    name: str | None = None
    model: str | None = None
    input: Any | None = None
    output: Any | None = None
    start_time: datetime
    end_time: datetime | None = None
    latency: float | None = None
    level: str
    status_message: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    cost: float | None = None
    cost_credits: float | None = None
    parent_observation_id: str | None = None
    metadata: dict[str, Any] | None = None


class TraceDetailOut(BaseModel):
    """A single Langfuse trace, scoped to the requesting admin's tenant.

    conversation_id/agent_id come from our own Message row, not Langfuse -
    get_trace_detail() doesn't know about either, so they default to None
    here and the endpoint fills them in from the message it already loaded.
    """

    id: str
    name: str | None = None
    timestamp: datetime
    latency: float | None = None
    total_cost: float | None = None
    total_credits: float | None = None
    input: Any | None = None
    output: Any | None = None
    observations: list[TraceObservationOut]
    conversation_id: uuid.UUID | None = None
    agent_id: str | None = None
