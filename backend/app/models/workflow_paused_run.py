import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowPausedRun(Base):
    """Transient scratch state for one paused workflow execution -- deleted
    once successfully resumed (to completion or to its next pause). This is
    not history; Message.pending_question is the durable chat-visible
    record of what was asked and answered.

    Deliberately separate from Message.pending_question: `variables` can
    contain whatever earlier steps fetched (employee records, balances, raw
    API responses), which must never reach the frontend.
    """
    __tablename__ = "workflow_paused_runs"
    __table_args__ = (
        UniqueConstraint("conversation_id", name="uq_workflow_paused_runs_conversation"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    agent_workflow_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False
    )
    workflow_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_workflow_versions.id", ondelete="SET NULL"), nullable=True
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    paused_at_node_id: Mapped[str] = mapped_column(String(100), nullable=False)
    variables: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)
    skipped_node_ids: Mapped[list[str]] = mapped_column(JSON(), nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
