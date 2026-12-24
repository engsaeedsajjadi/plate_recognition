from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

STATUSES = ("active", "inactive", "blocked")


class Vehicle(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        UniqueConstraint("id", "organization_id"),
        CheckConstraint("status IN ('active', 'inactive', 'blocked')", name="status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    category: Mapped[str | None] = mapped_column(String(64))
    make: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(64))
    color: Mapped[str | None] = mapped_column(String(32))
    owner_name: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="active")

    plates: Mapped[list[VehiclePlate]] = relationship(
        order_by="VehiclePlate.is_primary.desc(), VehiclePlate.plate", cascade="all, delete-orphan"
    )


class VehiclePlate(UUIDPrimaryKeyMixin, Base):
    """The primary plate and aliases. A plate belongs to at most one vehicle per organisation."""

    __tablename__ = "vehicle_plates"
    __table_args__ = (
        UniqueConstraint("organization_id", "plate"),
        ForeignKeyConstraint(
            ["vehicle_id", "organization_id"],
            ["vehicles.id", "vehicles.organization_id"],
            ondelete="CASCADE",
        ),
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(index=True)
    organization_id: Mapped[uuid.UUID]
    plate: Mapped[str] = mapped_column(String(64))
    is_primary: Mapped[bool] = mapped_column(default=False)
