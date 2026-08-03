import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformLLMSettings(Base):
    """
    Single-row, platform-wide config for the internal/infra LLM calls that
    aren't exposed through any agent's own settings: RAG query rewriting,
    agent-routing classification, orchestrator delegation, memory-conflict
    checks, and deep-mode reflection.

    Distinct from LLMSettings (per-tenant, editable by a tenant's own admin):
    this table has no tenant_id, carries no RLS policy, and is editable only
    by platform staff.
    """
    __tablename__ = "platform_llm_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)

    internal_model_eu_sovereign: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="mistral-large-2512"
    )
    internal_model_frontier: Mapped[str | None] = mapped_column(String(100), nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
