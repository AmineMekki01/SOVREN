import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Session(Base):
    """A login session with its own refresh-token rotation chain.

    Each login (password or SSO) creates a new row here. The refresh token
    carries this session's id as its `sid` claim, so refresh rotation is
    per-session, not per-user: a replayed token only revokes the one session
    it belongs to, not every session the user has on every device. This is
    what lets a user be logged in on desktop, web, and mobile at the same
    time without one login killing the others.

    Not in RLS_TABLES: the refresh endpoint runs via PlatformDb (no tenant
    in context yet), so RLS would make the session lookup fail. The user_id
    FK still links each session to a tenant-owned user row.
    """
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_token_version: Mapped[int] = mapped_column(
        Integer(), nullable=False, server_default="0"
    )
    refresh_token_rotated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
