import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ToolDefinition(Base):
    """Tenant-owned metadata for a registered agent tool."""

    __tablename__ = "tool_definitions"
    __table_args__ = (UniqueConstraint("tenant_id", "slug", name="uq_tool_definitions_tenant_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text(), nullable=False)
    handler_key: Mapped[str] = mapped_column(String(100), nullable=False)
    connector_slug: Mapped[str | None] = mapped_column(String(100), nullable=True)
    resource_scope: Mapped[dict[str, Any] | None] = mapped_column(JSON(), nullable=True)
    input_schema: Mapped[dict[str, Any] | None] = mapped_column(JSON(), nullable=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, server_default="General")
    read_only: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="1")
    is_enabled: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="1")
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
