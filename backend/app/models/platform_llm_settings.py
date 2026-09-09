import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformLLMSettings(Base):
    """
    Platform-wide LLM settings for internal/infra and eval-judge models.
    """
    __tablename__ = "platform_llm_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)

    internal_model_eu_sovereign: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="mistral-large-2512"
    )
    internal_model_frontier: Mapped[str | None] = mapped_column(String(100), nullable=True)

    eval_judge_model_eu_sovereign: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="mistral-small-2603"
    )
    eval_judge_model_frontier: Mapped[str | None] = mapped_column(String(100), nullable=True)

    vision_model_eu_sovereign: Mapped[str] = mapped_column(
        String(100), nullable=False, server_default="mistral-large-2512"
    )
    vision_model_frontier: Mapped[str | None] = mapped_column(String(100), nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
