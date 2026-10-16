import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.conversation_folder import ConversationFolder


class Conversation(Base):
    """
    Chat conversation model.
    
    This model stores conversation metadata for each user, including:
    - Conversation title
    - User association
    - Optional folder for organization
    - Creation and update timestamps
    """
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversation_folders.id", ondelete="SET NULL"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversation_folders.id", ondelete="SET NULL"), index=True, nullable=True
    )
    project_memory_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entry_agent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, server_default="chat")

    history_summary: Mapped[str | None] = mapped_column(Text(), nullable=True)
    history_summary_message_count: Mapped[int] = mapped_column(
        Integer(), nullable=False, server_default="0"
    )
    history_summary_fold_count: Mapped[int] = mapped_column(
        Integer(), nullable=False, server_default="0"
    )
    history_summary_source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    history_summary_partial_chars: Mapped[int] = mapped_column(
        Integer(), nullable=False, server_default="0"
    )
    history_summary_revision: Mapped[int] = mapped_column(
        Integer(), nullable=False, server_default="0"
    )
    shared_from_conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shared_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shared_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    shared_base_message_count: Mapped[int | None] = mapped_column(
        Integer(), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    folder: Mapped["ConversationFolder"] = relationship(
        "ConversationFolder", back_populates="conversations", foreign_keys=[folder_id]
    )
