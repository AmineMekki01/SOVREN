import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TokenUsage(Base):
    """Per-provider operation record for usage analysis and billing."""
    __tablename__ = "token_usage"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    actor_type: Mapped[str] = mapped_column(String(40), nullable=False, default="legacy", server_default="legacy")
    actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    agent_slug: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default="legacy", server_default="legacy")
    run_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(index=True, nullable=True)
    operation: Mapped[str] = mapped_column(String(80), nullable=False, default="legacy", server_default="legacy", index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown", server_default="unknown", index=True)
    billing_class: Mapped[str] = mapped_column(String(24), nullable=False, default="legacy", server_default="legacy", index=True)
    cost_status: Mapped[str] = mapped_column(String(24), nullable=False, default="legacy", server_default="legacy")
    cost_source: Mapped[str] = mapped_column(String(48), nullable=False, default="legacy", server_default="legacy")
    resource_units: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0")
    resource_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="tokens", server_default="tokens")
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_write_tokens_by_ttl: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    pricing_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pricing_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    usd_to_eur_rate_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True)
    billing_markup_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True)
    provider_cost_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    billed_cost_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
