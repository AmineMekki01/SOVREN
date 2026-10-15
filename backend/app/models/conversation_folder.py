import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class ConversationFolder(Base):
    """
    Conversation folder model.

    Allows users to organize conversations into named folders.
    """
    __tablename__ = "conversation_folders"

    __table_args__ = (CheckConstraint("NOT is_project OR project_id IS NULL", name="ck_project_not_nested"),)

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversation_folders.id", ondelete="CASCADE"), index=True, nullable=True
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_project: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    context: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    memory_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    color: Mapped[str | None] = mapped_column(String(7), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation", back_populates="folder", lazy="selectin", foreign_keys="Conversation.folder_id"
    )
