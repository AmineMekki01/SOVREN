import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgentWorkflowVersion(Base):
    """
    Immutable snapshot of a workflow's configuration at publish/rollback time.

    Each publish (or restore) archives the CURRENT live state here first, so
    history and rollback always have a full record -- mirrors AgentVersion
    for AgentSettings.
    """
    __tablename__ = "agent_workflow_versions"
    __table_args__ = (
        UniqueConstraint("agent_workflow_id", "version_number", name="uq_agent_workflow_versions_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_workflow_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer(), nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON(), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
