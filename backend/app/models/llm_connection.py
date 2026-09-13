import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LLMConnection(Base):
    """A tenant-owned OpenAI-compatible inference endpoint."""
    __tablename__ = "llm_connections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_llm_connection_tenant_name"),
        UniqueConstraint("id", "tenant_id", name="uq_llm_connection_id_tenant"),
        CheckConstraint("length(api_key_encrypted) > 0", name="ck_llm_connection_api_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    api_key_encrypted: Mapped[str] = mapped_column(Text(), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LLMConnectionModel(Base):
    """A model explicitly enabled by a tenant on one of its connections."""
    __tablename__ = "llm_connection_models"
    __table_args__ = (
        ForeignKeyConstraint(
            ["connection_id", "tenant_id"],
            ["llm_connections.id", "llm_connections.tenant_id"],
            ondelete="CASCADE",
            name="fk_llm_connection_model_tenant_connection",
        ),
        UniqueConstraint("tenant_id", "connection_id", "external_model_id", name="uq_llm_connection_model_external"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    external_model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False, server_default="32768")
    supports_tools: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
