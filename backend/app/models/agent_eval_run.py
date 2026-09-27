import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.agent_eval_result import AgentEvalResult
    from app.models.agent_settings import AgentSettings


class AgentEvalRun(Base):
    """An evaluation run — a batch of tests executed against an agent."""
    __tablename__ = "agent_eval_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_settings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    error_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    thresholds: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    config_source: Mapped[str] = mapped_column(String(20), nullable=False, server_default="published")
    config_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    config_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    test_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    test_snapshot: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    judge_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_versions.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)

    agent: Mapped["AgentSettings"] = relationship("AgentSettings")
    results: Mapped[list["AgentEvalResult"]] = relationship(
        "AgentEvalResult", back_populates="run", cascade="all, delete-orphan"
    )
