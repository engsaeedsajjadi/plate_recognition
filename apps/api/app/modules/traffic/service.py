"""Record a vehicle passage and apply access control, parking and alerts in one transaction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.traffic.engine import Decision, Rule, decide_access, parking_fee
from app.modules.traffic.models import (
    AccessDecision,
    AccessRule,
    Alert,
    ParkingFacility,
    ParkingSession,
    TrafficEvent,
)
from app.modules.vehicles.models import Vehicle, VehiclePlate


@dataclass(frozen=True)
class Passage:
    organization_id: uuid.UUID
    branch_id: uuid.UUID | None
    plate: str
    confidence: float
    certain: bool
    direction: str
    occurred_at: datetime
    source: str
    camera_id: uuid.UUID | None = None
    result_id: uuid.UUID | None = None
    source_event_id: str | None = None


@dataclass(frozen=True)
class Recorded:
    event: TrafficEvent
    decision: AccessDecision | None
    duplicate: bool


async def access_context(
    session: AsyncSession, organization_id: uuid.UUID, branch_id: uuid.UUID | None, plate: str
) -> tuple[Vehicle | None, set[str], list[Rule]]:
    vehicle = await session.scalar(
        select(Vehicle)
        .join(VehiclePlate, VehiclePlate.vehicle_id == Vehicle.id)
        .where(VehiclePlate.organization_id == organization_id, VehiclePlate.plate == plate)
    )
    plates = {plate}
    if vehicle is not None:
        plates |= set(
            await session.scalars(select(VehiclePlate.plate).where(VehiclePlate.vehicle_id == vehicle.id))
        )
    rows = await session.scalars(
        select(AccessRule).where(
            AccessRule.organization_id == organization_id,
            AccessRule.is_active,
            (AccessRule.branch_id.is_(None)) | (AccessRule.branch_id == branch_id),
        )
    )
    rules = [
        Rule(
            r.id,
            r.effect,
            r.plate,
            r.priority,
            r.valid_from,
            r.valid_until,
            r.start_time,
            r.end_time,
            r.weekdays,
        )
        for r in rows
    ]
    return vehicle, plates, rules


async def evaluate(
    session: AsyncSession,
    settings: Settings,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    plate: str,
    certain: bool,
    at: datetime,
) -> tuple[Decision, Vehicle | None]:
    vehicle, plates, rules = await access_context(session, organization_id, branch_id, plate)
    decision = decide_access(
        plates=plates,
        vehicle_status=vehicle.status if vehicle else None,
        certain=certain,
        rules=rules,
        local=at.astimezone(ZoneInfo(settings.timezone)),
    )
    return decision, vehicle


def alert(session: AsyncSession, passage: Passage, kind: str, severity: str, message: str) -> None:
    session.add(
        Alert(
            organization_id=passage.organization_id,
            branch_id=passage.branch_id,
            kind=kind,
            severity=severity,
            message=message[:500],
        )
    )


def close_session(
    facility: ParkingFacility, parking: ParkingSession, at: datetime, event_id: uuid.UUID | None
) -> None:
    parking.status = "closed"
    parking.exit_at = at
    parking.exit_event_id = event_id
    parking.fee = parking_fee(
        max(0.0, (at - parking.entry_at).total_seconds() / 60),
        free_minutes=facility.free_minutes,
        hourly_rate=facility.hourly_rate,
        daily_max=facility.daily_max,
    )


async def _apply_parking(session: AsyncSession, passage: Passage, event: TrafficEvent) -> None:
    facility = await session.scalar(
        select(ParkingFacility).where(
            ParkingFacility.organization_id == passage.organization_id,
            ParkingFacility.branch_id == passage.branch_id,
            ParkingFacility.is_active,
        )
    )
    if facility is None or passage.direction == "unknown":
        return
    current = await session.scalar(
        select(ParkingSession).where(
            ParkingSession.facility_id == facility.id,
            ParkingSession.plate == passage.plate,
            ParkingSession.status == "open",
        )
    )
    if passage.direction == "in":
        if current is not None:
            alert(session, passage, "missing_exit", "warning", f"Second entry without exit: {passage.plate}")
            return
        session.add(
            ParkingSession(
                organization_id=passage.organization_id,
                facility_id=facility.id,
                plate=passage.plate,
                entry_at=passage.occurred_at,
                entry_event_id=event.id,
            )
        )
    elif current is None:
        alert(session, passage, "missing_entry", "warning", f"Exit without entry: {passage.plate}")
    elif passage.occurred_at >= current.entry_at:
        close_session(facility, current, passage.occurred_at, event.id)


async def record_passage(session: AsyncSession, settings: Settings, passage: Passage) -> Recorded:
    """Idempotent for a repeated ``source_event_id`` and for repeated sightings within the dedupe window.

    The caller commits.
    """
    # serialise passages of one plate in one organisation (dedupe and the open parking session)
    lock = f"{passage.organization_id}:{passage.plate}"
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock, 0))))

    existing = None
    if passage.source_event_id:
        existing = await session.scalar(
            select(TrafficEvent).where(
                TrafficEvent.organization_id == passage.organization_id,
                TrafficEvent.source_event_id == passage.source_event_id,
            )
        )
    if existing is None:
        window = timedelta(seconds=settings.event_dedupe_s)
        existing = await session.scalar(
            select(TrafficEvent)
            .where(
                TrafficEvent.organization_id == passage.organization_id,
                TrafficEvent.plate == passage.plate,
                TrafficEvent.direction == passage.direction,
                TrafficEvent.camera_id.is_not_distinct_from(passage.camera_id),
                TrafficEvent.branch_id.is_not_distinct_from(passage.branch_id),
                TrafficEvent.occurred_at.between(passage.occurred_at - window, passage.occurred_at + window),
            )
            .limit(1)
        )
    if existing is not None:
        previous = await session.scalar(
            select(AccessDecision)
            .where(AccessDecision.event_id == existing.id)
            .order_by(AccessDecision.created_at.desc())
            .limit(1)
        )
        return Recorded(existing, previous, True)

    decision, vehicle = await evaluate(
        session,
        settings,
        passage.organization_id,
        passage.branch_id,
        passage.plate,
        passage.certain,
        passage.occurred_at,
    )
    event = TrafficEvent(id=uuid.uuid4(), vehicle_id=vehicle.id if vehicle else None, **passage.__dict__)
    session.add(event)
    await session.flush()
    access = AccessDecision(
        organization_id=passage.organization_id,
        event_id=event.id,
        outcome=decision.outcome,
        reason=decision.reason,
        rule_id=decision.rule_id,
    )
    session.add(access)
    if decision.reason == "vehicle_blocked":
        alert(session, passage, "blocked_vehicle", "critical", f"Blocked vehicle seen: {passage.plate}")
    elif decision.outcome == "manual":
        alert(session, passage, "manual_check", "info", f"Check this reading: {passage.plate}")
    # A denied vehicle did not get in, so it must not open a parking session; exits are always recorded.
    if passage.direction == "out" or decision.outcome == "allow":
        await _apply_parking(session, passage, event)
    await session.flush()
    return Recorded(event, access, False)
