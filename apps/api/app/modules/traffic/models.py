from __future__ import annotations

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _branch_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"])


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class TrafficEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "traffic_events"
    __table_args__ = (
        _branch_fk(),
        CheckConstraint("direction IN ('in', 'out', 'unknown')", name="direction"),
        UniqueConstraint("organization_id", "source_event_id"),
        Index("ix_traffic_events_org_time", "organization_id", "occurred_at"),
        Index("ix_traffic_events_org_plate", "organization_id", "plate"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID | None]
    camera_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cameras.id"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recognition_results.id", ondelete="SET NULL")
    )
    source_event_id: Mapped[str | None] = mapped_column(String(64))
    """Idempotency key of the sender (edge agent)."""
    plate: Mapped[str] = mapped_column(String(64))
    direction: Mapped[str] = mapped_column(String(8))
    confidence: Mapped[float] = mapped_column(Float)
    certain: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(16))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class AccessRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "access_rules"
    __table_args__ = (_branch_fk(), CheckConstraint("effect IN ('allow', 'deny')", name="effect"))

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    branch_id: Mapped[uuid.UUID | None]
    name: Mapped[str] = mapped_column(String(200))
    effect: Mapped[str] = mapped_column(String(8))
    plate: Mapped[str | None] = mapped_column(String(64))
    priority: Mapped[int] = mapped_column(Integer, default=0)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    weekdays: Mapped[str | None] = mapped_column(String(7))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class AccessDecision(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "access_decisions"
    __table_args__ = (CheckConstraint("outcome IN ('allow', 'deny', 'manual')", name="outcome"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("traffic_events.id", ondelete="CASCADE"), index=True
    )
    outcome: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(String(500))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("access_rules.id", ondelete="SET NULL"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    """None for automatic decisions."""
    created_at: Mapped[datetime] = _created()


class ParkingFacility(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "parking_facilities"
    __table_args__ = (
        _branch_fk(),
        UniqueConstraint("branch_id", name="uq_parking_facilities_branch_id"),
        CheckConstraint("capacity > 0 AND hourly_rate >= 0 AND free_minutes >= 0", name="values"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(index=True)
    branch_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[int] = mapped_column(Integer)
    free_minutes: Mapped[int] = mapped_column(Integer, default=0)
    hourly_rate: Mapped[int] = mapped_column(Integer, default=0)
    daily_max: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ParkingSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "parking_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="status"),
        Index(
            "uq_parking_sessions_open_plate",
            "facility_id",
            "plate",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    facility_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parking_facilities.id"))
    plate: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(8), default="open")
    entry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    exit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fee: Mapped[int | None] = mapped_column(Integer)
    entry_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("traffic_events.id", ondelete="SET NULL")
    )
    exit_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("traffic_events.id", ondelete="SET NULL")
    )
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Alert(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        _branch_fk(),
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="severity"),
        Index("ix_alerts_org_time", "organization_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID | None]
    kind: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(8))
    message: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created()
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class ApiKey(UUIDPrimaryKeyMixin, Base):
    """Credential of one edge device; bound to a branch and only able to send passage events."""

    __tablename__ = "api_keys"
    __table_args__ = (_branch_fk(),)

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    branch_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
