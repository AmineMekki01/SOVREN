import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.chat_attachment import ChatAttachment
    from app.models.message_feedback import MessageFeedback


class Message(Base):
    """
    Chat message model.

    This model stores individual messages in conversations, including:
    - Message content
    - Message role (user, assistant, system)
    - Agent association
    - Citations and references
    """
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="success")
    error_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    agent_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    citations: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)
    tool_calls_log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    workflow_runs: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    trace_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    chart_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    analysis_results: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), nullable=True, deferred=True)
    pending_question: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    contract_review: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
    )

    @property
    def has_trace(self) -> bool:
        return self.trace_url is not None

    attachments: Mapped[list["ChatAttachment"]] = relationship(
        "ChatAttachment",
        back_populates="message",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    feedback: Mapped[list["MessageFeedback"]] = relationship(
        "MessageFeedback",
        back_populates="message",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
