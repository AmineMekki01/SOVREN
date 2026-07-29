import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LLMSettings(Base):
    """
    Global configuration for LLM providers.

    Single-row table editable by admins. Controls:
    - Which sovereignty profile (jurisdiction) this tenant runs under
    - How much of the tenant's LLM traffic is captured in traces
    """
    __tablename__ = "llm_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    sovereignty_profile: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="eu_sovereign"
    )

    include_sovereign_models: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="0"
    )

    tracing_mode: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="full"
    )

    eval_judge_model: Mapped[str | None] = mapped_column(String(100), nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
