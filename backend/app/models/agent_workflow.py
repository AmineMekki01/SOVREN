import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, JSON, DateTime, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgentWorkflow(Base):
    """
    Agent-to-agent workflow definition.

    Stores DAG-based workflows owned by a parent agent. When enabled, the
    parent agent's normal LLM execution is replaced by executing the
    workflow steps sequentially, invoking sub-agents with rendered prompts.

    Follows the same draft/publish lifecycle as AgentSettings: edits land in
    draft_definition and only take effect (become name/definition/enabled)
    once publish is called, which also archives the prior live state as a
    new AgentWorkflowVersion.
    """
    __tablename__ = "agent_workflows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "owner_agent_slug"],
            ["agent_settings.tenant_id", "agent_settings.slug"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tenant_id", "owner_agent_slug", "slug",
            name="uq_agent_workflows_tenant_owner_slug",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_agent_slug: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    trigger_description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    enabled: Mapped[bool] = mapped_column(nullable=False, server_default="0")
    definition: Mapped[dict[str, Any] | None] = mapped_column(JSON(), nullable=True)
    draft_definition: Mapped[dict[str, Any] | None] = mapped_column(JSON(), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="0")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_workflow_versions.id", ondelete="SET NULL"), nullable=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_skipped_steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
