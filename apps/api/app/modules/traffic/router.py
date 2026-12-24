"""Passage events, access control, parking, alerts, reports, analytics and edge ingestion."""

from __future__ import annotations

import csv
import hashlib
import io
import secrets
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select

from ai.validation import PlateValidator, normalize_plate_text
from app.core.deps import (
    Allowed,
    Principal,
    SessionDep,
    SettingsDep,
    audit,
    not_found,
    unauthorized,
)
from app.core.errors import AppError
from app.core.pagination import Limit, Offset, Page
from app.modules.cameras.models import Camera
from app.modules.cameras.router import org_camera
from app.modules.identity.permissions import Permission
from app.modules.identity.router import commit_unique, org_branch
from app.modules.recognition.models import RecognitionResult
from app.modules.traffic import service
from app.modules.traffic.models import (
    AccessDecision,
    AccessRule,
    Alert,
    ApiKey,
    ParkingFacility,
    ParkingSession,
    TrafficEvent,
)
from app.modules.vehicles.models import Vehicle

router = APIRouter()
Plate = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Direction = Literal["in", "out", "unknown"]


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def plate_value(raw: str) -> str:
    plate = normalize_plate_text(raw)
    if PlateValidator().validate(plate).status == "unknown":
        raise AppError("invalid_plate", "Not a recognised plate format", status_code=422)
    return plate


def scoped(model, principal: Principal) -> list:
    found = [model.organization_id == principal.organization_id]
    if principal.branch_id is not None:
        found.append(model.branch_id == principal.branch_id)
    return found


async def page(session, model, conditions, order, limit: int, offset: int, out) -> Page:
    total = await session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
    rows = await session.scalars(select(model).where(*conditions).order_by(order).limit(limit).offset(offset))
    return Page(items=[out.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


def note(session, request, principal: Principal, action: str, target: str, target_id, details=None) -> None:
    audit(
        session,
        request,
        action,
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type=target,
        target_id=target_id,
        details=details,
    )


# --- events -----------------------------------------------------------------------------------------


class EventOut(Orm):
    id: uuid.UUID
    branch_id: uuid.UUID | None
    camera_id: uuid.UUID | None
    vehicle_id: uuid.UUID | None
    result_id: uuid.UUID | None
    plate: str
    direction: Direction
    confidence: float
    certain: bool
    source: str
    occurred_at: datetime
    outcome: str | None = None
    reason: str | None = None


class ManualEventIn(BaseModel):
    plate: Plate
    direction: Direction
    branch_id: uuid.UUID | None = None


async def with_decisions(session, events: list[TrafficEvent]) -> list[EventOut]:
    rows = await session.scalars(
        select(AccessDecision)
        .where(AccessDecision.event_id.in_([e.id for e in events]))
        .order_by(AccessDecision.created_at)
    )
    latest = {d.event_id: d for d in rows}
    result = []
    for event in events:
        out = EventOut.model_validate(event)
        if d := latest.get(event.id):
            out.outcome, out.reason = d.outcome, d.reason
        result.append(out)
    return result


@router.get("/events", response_model=Page[EventOut], tags=["events"])
async def list_events(
    session: SessionDep,
    principal: Allowed(Permission.RECOGNITION_READ),
    plate: Annotated[str | None, Query(max_length=32)] = None,
    camera_id: uuid.UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = scoped(TrafficEvent, principal)
    if plate:
        conditions.append(TrafficEvent.plate.contains(normalize_plate_text(plate), autoescape=True))
    if camera_id:
        conditions.append(TrafficEvent.camera_id == camera_id)
    total = await session.scalar(select(func.count()).select_from(TrafficEvent).where(*conditions)) or 0
    events = list(
        await session.scalars(
            select(TrafficEvent)
            .where(*conditions)
            .order_by(TrafficEvent.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return Page(items=await with_decisions(session, events), total=total, limit=limit, offset=offset)


@router.post("/events", response_model=EventOut, status_code=201, tags=["events"])
async def manual_event(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: Allowed(Permission.RECOGNITION_REVIEW),
    body: ManualEventIn,
):
    """A passage typed in by an operator."""
    branch_id = body.branch_id or principal.branch_id
    if branch_id:
        await org_branch(session, principal, branch_id)
    recorded = await service.record_passage(
        session,
        settings,
        service.Passage(
            organization_id=principal.organization_id,
            branch_id=branch_id,
            plate=plate_value(body.plate),
            confidence=1.0,
            certain=True,
            direction=body.direction,
            occurred_at=datetime.now(UTC),
            source="manual",
        ),
    )
    note(session, request, principal, "event.manual", "traffic_event", recorded.event.id)
    await session.commit()
    return (await with_decisions(session, [recorded.event]))[0]


# --- access -----------------------------------------------------------------------------------------


class RuleIn(BaseModel):
    name: Name
    effect: Literal["allow", "deny"]
    plate: Plate | None = None
    branch_id: uuid.UUID | None = None
    priority: int = Field(default=0, ge=-1000, le=1000)
    valid_from: date | None = None
    valid_until: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    weekdays: Annotated[str, StringConstraints(pattern=r"^[0-6]{1,7}$")] | None = None
    is_active: bool = True


class RuleOut(Orm, RuleIn):
    id: uuid.UUID
    plate: str | None = None


class CheckIn(BaseModel):
    plate: Plate
    branch_id: uuid.UUID | None = None


class CheckOut(BaseModel):
    plate: str
    outcome: str
    reason: str
    rule_id: uuid.UUID | None
    registered: bool


class OverrideIn(BaseModel):
    event_id: uuid.UUID
    outcome: Literal["allow", "deny"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class DecisionOut(Orm):
    id: uuid.UUID
    event_id: uuid.UUID
    outcome: str
    reason: str
    rule_id: uuid.UUID | None
    decided_by: uuid.UUID | None
    created_at: datetime


async def _rule(session, principal: Principal, rule_id: uuid.UUID) -> AccessRule:
    rule = await session.scalar(
        select(AccessRule).where(AccessRule.id == rule_id, *scoped(AccessRule, principal))
    )
    if rule is None:
        raise not_found("Rule")
    return rule


async def _rule_values(session, principal: Principal, body: RuleIn) -> dict:
    values = body.model_dump()
    values["branch_id"] = body.branch_id or principal.branch_id
    principal.check_branch(values["branch_id"])
    if values["branch_id"]:
        await org_branch(session, principal, values["branch_id"])
    values["plate"] = plate_value(body.plate) if body.plate else None
    return values


@router.get("/access/rules", response_model=list[RuleOut], tags=["access"])
async def list_rules(session: SessionDep, principal: Allowed(Permission.ACCESS_READ)):
    # branch-limited users also see organisation-wide rules, but cannot change them
    conditions = [AccessRule.organization_id == principal.organization_id]
    if principal.branch_id:
        conditions.append((AccessRule.branch_id == principal.branch_id) | (AccessRule.branch_id.is_(None)))
    rows = await session.scalars(select(AccessRule).where(*conditions).order_by(AccessRule.priority.desc()))
    return [RuleOut.model_validate(r) for r in rows]


@router.post("/access/rules", response_model=RuleOut, status_code=201, tags=["access"])
async def create_rule(
    request: Request, session: SessionDep, principal: Allowed(Permission.ACCESS_WRITE), body: RuleIn
):
    rule = AccessRule(
        id=uuid.uuid4(),
        organization_id=principal.organization_id,
        **await _rule_values(session, principal, body),
    )
    session.add(rule)
    note(session, request, principal, "access_rule.created", "access_rule", rule.id)
    await session.commit()
    return RuleOut.model_validate(rule)


@router.patch("/access/rules/{rule_id}", response_model=RuleOut, tags=["access"])
async def update_rule(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.ACCESS_WRITE),
    rule_id: uuid.UUID,
    body: dict,
):
    rule = await _rule(session, principal, rule_id)
    merged = {name: getattr(rule, name) for name in RuleIn.model_fields} | body
    try:
        checked = RuleIn.model_validate(merged)
    except ValueError as exc:
        raise AppError("validation_error", "Request validation failed", status_code=422) from exc
    for key, value in (await _rule_values(session, principal, checked)).items():
        setattr(rule, key, value)
    note(session, request, principal, "access_rule.updated", "access_rule", rule.id)
    await session.commit()
    return RuleOut.model_validate(rule)


@router.delete("/access/rules/{rule_id}", status_code=204, tags=["access"])
async def delete_rule(
    request: Request, session: SessionDep, principal: Allowed(Permission.ACCESS_WRITE), rule_id: uuid.UUID
) -> None:
    rule = await _rule(session, principal, rule_id)
    await session.delete(rule)
    note(session, request, principal, "access_rule.deleted", "access_rule", rule_id)
    await session.commit()


@router.post("/access/check", response_model=CheckOut, tags=["access"])
async def check_access(
    session: SessionDep,
    settings: SettingsDep,
    principal: Allowed(Permission.ACCESS_READ),
    body: CheckIn,
):
    """Dry run: what would happen if this plate were read with certainty now. Nothing is stored."""
    branch_id = body.branch_id or principal.branch_id
    if branch_id:
        await org_branch(session, principal, branch_id)
    plate = plate_value(body.plate)
    decision, vehicle = await service.evaluate(
        session, settings, principal.organization_id, branch_id, plate, True, datetime.now(UTC)
    )
    return CheckOut(plate=plate, registered=vehicle is not None, **decision.__dict__)


@router.get("/access/decisions", response_model=Page[DecisionOut], tags=["access"])
async def list_decisions(
    session: SessionDep,
    principal: Allowed(Permission.ACCESS_READ),
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = [AccessDecision.organization_id == principal.organization_id]
    if principal.branch_id:
        conditions.append(
            AccessDecision.event_id.in_(select(TrafficEvent.id).where(*scoped(TrafficEvent, principal)))
        )
    return await page(
        session, AccessDecision, conditions, AccessDecision.created_at.desc(), limit, offset, DecisionOut
    )


@router.post("/access/decisions", response_model=DecisionOut, status_code=201, tags=["access"])
async def override_decision(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.RECOGNITION_REVIEW),
    body: OverrideIn,
):
    """An operator's decision for one passage. Earlier decisions are kept."""
    event = await session.scalar(
        select(TrafficEvent).where(TrafficEvent.id == body.event_id, *scoped(TrafficEvent, principal))
    )
    if event is None:
        raise not_found("Event")
    decision = AccessDecision(
        id=uuid.uuid4(),
        organization_id=principal.organization_id,
        event_id=event.id,
        outcome=body.outcome,
        reason=body.reason,
        decided_by=principal.user_id,
    )
    session.add(decision)
    note(session, request, principal, "access.override", "traffic_event", event.id, {"outcome": body.outcome})
    await session.commit()
    await session.refresh(decision)
    return DecisionOut.model_validate(decision)


# --- parking ----------------------------------------------------------------------------------------


class FacilityIn(BaseModel):
    branch_id: uuid.UUID
    name: Name
    capacity: int = Field(ge=1, le=1_000_000)
    free_minutes: int = Field(default=0, ge=0, le=100_000)
    hourly_rate: int = Field(default=0, ge=0, le=100_000_000)
    daily_max: int | None = Field(default=None, ge=0, le=1_000_000_000)


class FacilityPatch(BaseModel):
    name: Name | None = None
    capacity: int | None = Field(default=None, ge=1, le=1_000_000)
    free_minutes: int | None = Field(default=None, ge=0, le=100_000)
    hourly_rate: int | None = Field(default=None, ge=0, le=100_000_000)
    daily_max: int | None = Field(default=None, ge=0, le=1_000_000_000)
    is_active: bool | None = None


class FacilityOut(Orm, FacilityIn):
    id: uuid.UUID
    is_active: bool
    occupied: int = 0


class SessionOut(Orm):
    id: uuid.UUID
    facility_id: uuid.UUID
    plate: str
    status: str
    entry_at: datetime
    exit_at: datetime | None
    fee: int | None


async def _facilities(session, principal: Principal) -> list[FacilityOut]:
    rows = list(
        await session.scalars(
            select(ParkingFacility).where(*scoped(ParkingFacility, principal)).order_by(ParkingFacility.name)
        )
    )
    counts = dict(
        (
            await session.execute(
                select(ParkingSession.facility_id, func.count())
                .where(
                    ParkingSession.organization_id == principal.organization_id,
                    ParkingSession.status == "open",
                )
                .group_by(ParkingSession.facility_id)
            )
        ).all()
    )
    result = []
    for row in rows:
        out = FacilityOut.model_validate(row)
        out.occupied = counts.get(row.id, 0)
        result.append(out)
    return result


@router.get("/parking/facilities", response_model=list[FacilityOut], tags=["parking"])
async def list_facilities(session: SessionDep, principal: Allowed(Permission.PARKING_READ)):
    return await _facilities(session, principal)


@router.get("/parking/occupancy", response_model=list[FacilityOut], tags=["parking"])
async def occupancy(session: SessionDep, principal: Allowed(Permission.PARKING_READ)):
    return await _facilities(session, principal)


@router.post("/parking/facilities", response_model=FacilityOut, status_code=201, tags=["parking"])
async def create_facility(
    request: Request, session: SessionDep, principal: Allowed(Permission.PARKING_WRITE), body: FacilityIn
):
    await org_branch(session, principal, body.branch_id)
    facility = ParkingFacility(
        id=uuid.uuid4(), organization_id=principal.organization_id, is_active=True, **body.model_dump()
    )
    session.add(facility)
    note(session, request, principal, "facility.created", "parking_facility", facility.id)
    await commit_unique(session, "This branch already has a parking facility")
    return FacilityOut.model_validate(facility)


@router.patch("/parking/facilities/{facility_id}", response_model=FacilityOut, tags=["parking"])
async def update_facility(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.PARKING_WRITE),
    facility_id: uuid.UUID,
    body: FacilityPatch,
):
    facility = await session.scalar(
        select(ParkingFacility).where(ParkingFacility.id == facility_id, *scoped(ParkingFacility, principal))
    )
    if facility is None:
        raise not_found("Facility")
    changes = body.model_dump(exclude_unset=True)
    if any(v is None for k, v in changes.items() if k != "daily_max"):
        raise AppError("invalid_request", "Only daily_max may be null", status_code=422)
    for key, value in changes.items():
        setattr(facility, key, value)
    note(session, request, principal, "facility.updated", "parking_facility", facility.id, changes)
    await session.commit()
    return FacilityOut.model_validate(facility)


@router.get("/parking/sessions", response_model=Page[SessionOut], tags=["parking"])
async def list_sessions(
    session: SessionDep,
    principal: Allowed(Permission.PARKING_READ),
    status: Literal["open", "closed"] | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = [
        ParkingSession.facility_id.in_(select(ParkingFacility.id).where(*scoped(ParkingFacility, principal)))
    ]
    if status:
        conditions.append(ParkingSession.status == status)
    return await page(
        session, ParkingSession, conditions, ParkingSession.entry_at.desc(), limit, offset, SessionOut
    )


@router.post("/parking/sessions/{session_id}/close", response_model=SessionOut, tags=["parking"])
async def close_parking_session(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.PARKING_WRITE),
    session_id: uuid.UUID,
):
    """Manual exit (missed exit reading)."""
    row = (
        await session.execute(
            select(ParkingSession, ParkingFacility)
            .join(ParkingFacility, ParkingFacility.id == ParkingSession.facility_id)
            .where(ParkingSession.id == session_id, *scoped(ParkingFacility, principal))
            .with_for_update(of=ParkingSession)
        )
    ).first()
    if row is None:
        raise not_found("Session")
    parking, facility = row
    if parking.status != "open":
        raise AppError("conflict", "The session is already closed", status_code=409)
    service.close_session(facility, parking, datetime.now(UTC), None)
    parking.closed_by = principal.user_id
    note(session, request, principal, "parking.closed", "parking_session", parking.id, {"fee": parking.fee})
    await session.commit()
    return SessionOut.model_validate(parking)


# --- alerts -----------------------------------------------------------------------------------------


class AlertOut(Orm):
    id: uuid.UUID
    branch_id: uuid.UUID | None
    kind: str
    severity: str
    message: str
    created_at: datetime
    acknowledged_at: datetime | None


@router.get("/alerts", response_model=Page[AlertOut], tags=["alerts"])
async def list_alerts(
    session: SessionDep,
    principal: Allowed(Permission.RECOGNITION_READ),
    open_only: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = scoped(Alert, principal)
    if open_only:
        conditions.append(Alert.acknowledged_at.is_(None))
    return await page(session, Alert, conditions, Alert.created_at.desc(), limit, offset, AlertOut)


@router.patch("/alerts/{alert_id}", response_model=AlertOut, tags=["alerts"])
async def acknowledge_alert(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.RECOGNITION_REVIEW),
    alert_id: uuid.UUID,
):
    alert = await session.scalar(select(Alert).where(Alert.id == alert_id, *scoped(Alert, principal)))
    if alert is None:
        raise not_found("Alert")
    if alert.acknowledged_at is None:
        alert.acknowledged_at, alert.acknowledged_by = datetime.now(UTC), principal.user_id
        note(session, request, principal, "alert.acknowledged", "alert", alert.id)
        await session.commit()
    return AlertOut.model_validate(alert)


# --- analytics and reports --------------------------------------------------------------------------


def _day_start(settings) -> datetime:
    zone = ZoneInfo(settings.timezone)
    return datetime.combine(datetime.now(zone).date(), time.min, zone)


@router.get("/analytics/overview", tags=["analytics"])
async def overview(
    session: SessionDep, settings: SettingsDep, principal: Allowed(Permission.RECOGNITION_READ)
) -> dict[str, int]:
    async def count(model, *conditions) -> int:
        return await session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0

    cameras = scoped(Camera, principal)
    parked = ParkingSession.facility_id.in_(
        select(ParkingFacility.id).where(*scoped(ParkingFacility, principal))
    )
    return {
        "passages_today": await count(
            TrafficEvent,
            *scoped(TrafficEvent, principal),
            TrafficEvent.occurred_at >= _day_start(settings),
        ),
        "pending_reviews": await count(
            RecognitionResult,
            *scoped(RecognitionResult, principal),
            RecognitionResult.review_status == "pending",
        ),
        "registered_vehicles": await count(Vehicle, Vehicle.organization_id == principal.organization_id),
        "parked": await count(ParkingSession, parked, ParkingSession.status == "open"),
        "cameras_online": await count(Camera, *cameras, Camera.connection == "online", Camera.is_active),
        "cameras_offline": await count(Camera, *cameras, Camera.connection == "offline", Camera.is_active),
        "open_alerts": await count(Alert, *scoped(Alert, principal), Alert.acknowledged_at.is_(None)),
    }


def _csv(filename: str, header: list[str], rows: list[list]) -> Response:
    def safe(value: object) -> object:
        # stop spreadsheet programs from running a cell as a formula
        return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" else value

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows([safe(v) for v in row] for row in rows)
    return Response(
        "\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


Days = Annotated[int, Query(ge=1, le=366)]
REPORT_LIMIT = 50_000


@router.get("/reports/traffic", tags=["reports"])
async def traffic_report(
    session: SessionDep, principal: Allowed(Permission.RECOGNITION_READ), days: Days = 30
) -> Response:
    events = list(
        await session.scalars(
            select(TrafficEvent)
            .where(
                *scoped(TrafficEvent, principal),
                TrafficEvent.occurred_at >= datetime.now(UTC) - timedelta(days=days),
            )
            .order_by(TrafficEvent.occurred_at.desc())
            .limit(REPORT_LIMIT)
        )
    )
    rows = [
        [e.occurred_at.isoformat(), e.plate, e.direction, e.outcome, e.reason, e.confidence, e.source]
        for e in await with_decisions(session, events)
    ]
    return _csv(
        "traffic.csv", ["time_utc", "plate", "direction", "outcome", "reason", "confidence", "source"], rows
    )


@router.get("/reports/parking", tags=["reports"])
async def parking_report(
    session: SessionDep, principal: Allowed(Permission.PARKING_READ), days: Days = 30
) -> Response:
    rows = await session.execute(
        select(ParkingSession, ParkingFacility.name)
        .join(ParkingFacility, ParkingFacility.id == ParkingSession.facility_id)
        .where(
            *scoped(ParkingFacility, principal),
            ParkingSession.entry_at >= datetime.now(UTC) - timedelta(days=days),
        )
        .order_by(ParkingSession.entry_at.desc())
        .limit(REPORT_LIMIT)
    )
    return _csv(
        "parking.csv",
        ["facility", "plate", "entry_utc", "exit_utc", "fee", "status"],
        [
            [
                name,
                s.plate,
                s.entry_at.isoformat(),
                s.exit_at.isoformat() if s.exit_at else "",
                s.fee,
                s.status,
            ]
            for s, name in rows
        ],
    )


# --- edge devices -----------------------------------------------------------------------------------


class ApiKeyIn(BaseModel):
    name: Name
    branch_id: uuid.UUID


class ApiKeyOut(Orm):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@router.get("/api-keys", response_model=list[ApiKeyOut], tags=["edge"])
async def list_keys(session: SessionDep, principal: Allowed(Permission.USER_WRITE)):
    rows = await session.scalars(
        select(ApiKey).where(*scoped(ApiKey, principal)).order_by(ApiKey.created_at.desc())
    )
    return [ApiKeyOut.model_validate(r) for r in rows]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201, tags=["edge"])
async def create_key(
    request: Request, session: SessionDep, principal: Allowed(Permission.USER_WRITE), body: ApiKeyIn
):
    await org_branch(session, principal, body.branch_id)
    key = f"anpr_{secrets.token_urlsafe(32)}"
    row = ApiKey(
        id=uuid.uuid4(),
        organization_id=principal.organization_id,
        branch_id=body.branch_id,
        name=body.name,
        prefix=key[:12],
        key_hash=_hash(key),
    )
    session.add(row)
    note(session, request, principal, "api_key.created", "api_key", row.id)
    await session.commit()
    await session.refresh(row)
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), key=key)


@router.delete("/api-keys/{key_id}", status_code=204, tags=["edge"])
async def revoke_key(
    request: Request, session: SessionDep, principal: Allowed(Permission.USER_WRITE), key_id: uuid.UUID
) -> None:
    row = await session.scalar(select(ApiKey).where(ApiKey.id == key_id, *scoped(ApiKey, principal)))
    if row is None:
        raise not_found("API key")
    row.revoked_at = row.revoked_at or datetime.now(UTC)
    note(session, request, principal, "api_key.revoked", "api_key", row.id)
    await session.commit()


class IngestIn(BaseModel):
    source_event_id: Annotated[str, StringConstraints(min_length=8, max_length=64)]
    plate: Plate
    direction: Direction
    confidence: float = Field(ge=0, le=1)
    certain: bool
    occurred_at: AwareDatetime
    camera_id: uuid.UUID | None = None


class IngestOut(BaseModel):
    event_id: uuid.UUID
    outcome: str | None
    duplicate: bool


async def edge_key(
    session: SessionDep, x_api_key: Annotated[str | None, Header(max_length=128)] = None
) -> ApiKey:
    key = None
    if x_api_key:
        key = await session.scalar(
            select(ApiKey).where(ApiKey.key_hash == _hash(x_api_key), ApiKey.revoked_at.is_(None))
        )
    if key is None:
        raise unauthorized()
    return key


@router.post("/edge/events", response_model=IngestOut, tags=["edge"])
async def ingest(
    session: SessionDep,
    settings: SettingsDep,
    key: Annotated[ApiKey, Depends(edge_key)],
    body: IngestIn,
):
    """Passage sent by an edge agent. Safe to retry with the same ``source_event_id``."""
    if body.camera_id:
        principal = Principal(key.id, key.organization_id, "viewer", key.branch_id, False)  # type: ignore[arg-type]
        await org_camera(session, principal, body.camera_id)
    if body.occurred_at > datetime.now(UTC) + timedelta(minutes=5):
        raise AppError(
            "invalid_time", "occurred_at is in the future; check the device clock", status_code=422
        )
    recorded = await service.record_passage(
        session,
        settings,
        service.Passage(
            organization_id=key.organization_id,
            branch_id=key.branch_id,
            plate=plate_value(body.plate),
            confidence=body.confidence,
            certain=body.certain,
            direction=body.direction,
            occurred_at=body.occurred_at,
            source="edge",
            camera_id=body.camera_id,
            source_event_id=body.source_event_id,
        ),
    )
    key.last_used_at = datetime.now(UTC)
    await session.commit()
    return IngestOut(
        event_id=recorded.event.id,
        outcome=recorded.decision.outcome if recorded.decision else None,
        duplicate=recorded.duplicate,
    )
