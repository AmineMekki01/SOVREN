"""Platform-owned model definitions and catalogue controls, never tenant credentials."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CatalogueModel(Base):
    """A staff-reviewed provider model; pending discoveries cannot serve inference."""
    __tablename__ = "model_catalogue"
    __table_args__ = (
        UniqueConstraint("provider", "provider_model_id", name="uq_catalogue_provider_model"),
        CheckConstraint("status IN ('pending','active','deprecated','retired')", name="ck_catalogue_status"),
        CheckConstraint("provider IN ('openai','anthropic','mistral','scaleway')", name="ck_catalogue_provider"),
    )
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(100))


class CatalogueSettings(Base):
    """Singleton generation/default and per-provider discovery settings."""
    __tablename__ = "model_catalogue_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    default_model_id: Mapped[str] = mapped_column(ForeignKey("model_catalogue.id"), nullable=False)
    provider_sync: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
