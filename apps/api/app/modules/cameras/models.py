from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

DIRECTIONS = ("in", "out", "both")


class Camera(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cameras"
    __table_args__ = (
        UniqueConstraint("branch_id", "name"),
        CheckConstraint("direction IN ('in', 'out', 'both')", name="direction"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"]),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(index=True)
    branch_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(500))
    direction: Mapped[str] = mapped_column(String(8))
    stream_url_encrypted: Mapped[str | None] = mapped_column(Text)
    stream_address: Mapped[str | None] = mapped_column(String(300))
    """scheme://host:port only - safe to show."""
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    connection: Mapped[str] = mapped_column(String(8), default="unknown", server_default="unknown")
    """online | offline | unknown, written by the camera worker."""
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
