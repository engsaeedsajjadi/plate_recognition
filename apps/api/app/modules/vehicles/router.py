"""Vehicle registry. Vehicles belong to the organisation (all its branches)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ai.validation import PlateValidator, normalize_plate_text
from app.core.deps import Allowed, Principal, SessionDep, audit, not_found
from app.core.errors import AppError
from app.core.pagination import Limit, Offset, Page
from app.modules.identity.permissions import Permission
from app.modules.identity.router import commit_unique
from app.modules.recognition.models import RecognitionResult
from app.modules.vehicles.models import Vehicle, VehiclePlate

router = APIRouter(prefix="/vehicles", tags=["vehicles"])

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]
Plate = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Status = Literal["active", "inactive", "blocked"]


class VehicleFields(BaseModel):
    category: Short | None = None
    make: Short | None = None
    model: Short | None = None
    color: Annotated[str, StringConstraints(max_length=32)] | None = None
    owner_name: Annotated[str, StringConstraints(max_length=200)] | None = None
    notes: Annotated[str, StringConstraints(max_length=4000)] | None = None


class VehicleIn(VehicleFields):
    plate: Plate
    aliases: list[Plate] = Field(default_factory=list, max_length=5)
    status: Status = "active"


class VehiclePatch(VehicleFields):
    status: Status | None = None


class VehicleOut(VehicleFields):
    id: uuid.UUID
    plate: str
    aliases: list[str]
    status: Status
    created_at: datetime


class SightingOut(BaseModel):
    result_id: uuid.UUID
    plate: str
    confidence: float
    decision: str
    review_status: str
    seen_at: datetime


def _plate(raw: str) -> str:
    plate = normalize_plate_text(raw)
    if PlateValidator().validate(plate).status == "unknown":
        raise AppError(
            "invalid_plate",
            "The plate does not match any registered plate format",
            status_code=422,
            details={"normalized": plate},
        )
    return plate


def _out(v: Vehicle) -> VehicleOut:
    primary = next((p.plate for p in v.plates if p.is_primary), "")
    return VehicleOut(
        id=v.id,
        plate=primary,
        aliases=[p.plate for p in v.plates if not p.is_primary],
        status=v.status,  # type: ignore[arg-type]
        created_at=v.created_at,
        **{f: getattr(v, f) for f in VehicleFields.model_fields},
    )


async def _get(session, principal: Principal, vehicle_id: uuid.UUID) -> Vehicle:
    vehicle = await session.scalar(
        select(Vehicle)
        .where(Vehicle.id == vehicle_id, Vehicle.organization_id == principal.organization_id)
        .options(selectinload(Vehicle.plates))
        .execution_options(populate_existing=True)
    )
    if vehicle is None:
        raise not_found("Vehicle")
    return vehicle


def _audit(session, request, principal: Principal, action: str, vehicle_id, details=None) -> None:
    audit(
        session,
        request,
        action,
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type="vehicle",
        target_id=vehicle_id,
        details=details,
    )


@router.get("", response_model=Page[VehicleOut])
async def list_vehicles(
    session: SessionDep,
    principal: Allowed(Permission.VEHICLE_READ),
    plate: Annotated[str | None, Query(max_length=32)] = None,
    status: Status | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = [Vehicle.organization_id == principal.organization_id]
    if plate:
        conditions.append(
            Vehicle.plates.any(VehiclePlate.plate.contains(normalize_plate_text(plate), autoescape=True))
        )
    if status:
        conditions.append(Vehicle.status == status)
    total = await session.scalar(select(func.count()).select_from(Vehicle).where(*conditions)) or 0
    rows = await session.scalars(
        select(Vehicle)
        .where(*conditions)
        .options(selectinload(Vehicle.plates))
        .order_by(Vehicle.created_at.desc(), Vehicle.id)
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[_out(v) for v in rows], total=total, limit=limit, offset=offset)


@router.post("", response_model=VehicleOut, status_code=201)
async def create_vehicle(
    request: Request, session: SessionDep, principal: Allowed(Permission.VEHICLE_WRITE), body: VehicleIn
):
    primary = _plate(body.plate)
    aliases = [p for p in dict.fromkeys(_plate(a) for a in body.aliases) if p != primary]
    vehicle = Vehicle(
        id=uuid.uuid4(),
        organization_id=principal.organization_id,
        status=body.status,
        **body.model_dump(include=set(VehicleFields.model_fields)),
    )
    vehicle.plates = [
        VehiclePlate(organization_id=principal.organization_id, plate=p, is_primary=p == primary)
        for p in [primary, *aliases]
    ]
    session.add(vehicle)
    _audit(session, request, principal, "vehicle.created", vehicle.id)
    await commit_unique(session, "A vehicle with one of these plates already exists")
    return _out(await _get(session, principal, vehicle.id))


@router.get("/{vehicle_id}", response_model=VehicleOut)
async def get_vehicle(
    session: SessionDep, principal: Allowed(Permission.VEHICLE_READ), vehicle_id: uuid.UUID
):
    return _out(await _get(session, principal, vehicle_id))


@router.patch("/{vehicle_id}", response_model=VehicleOut)
async def update_vehicle(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.VEHICLE_WRITE),
    vehicle_id: uuid.UUID,
    body: VehiclePatch,
):
    vehicle = await _get(session, principal, vehicle_id)
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is None:
        raise AppError("invalid_request", "status cannot be null", status_code=422)
    for key, value in changes.items():
        setattr(vehicle, key, value)
    _audit(session, request, principal, "vehicle.updated", vehicle.id, {"fields": sorted(changes)})
    await session.commit()
    return _out(await _get(session, principal, vehicle.id))


@router.get("/{vehicle_id}/history", response_model=Page[SightingOut])
async def vehicle_history(
    session: SessionDep,
    principal: Allowed(Permission.VEHICLE_READ),
    vehicle_id: uuid.UUID,
    limit: Limit = 50,
    offset: Offset = 0,
):
    vehicle = await _get(session, principal, vehicle_id)
    if not principal.can(Permission.RECOGNITION_READ):
        raise not_found("Vehicle")
    conditions = [
        RecognitionResult.organization_id == principal.organization_id,
        RecognitionResult.final_text.in_([p.plate for p in vehicle.plates]),
        RecognitionResult.review_status != "rejected",
    ]
    if principal.branch_id:
        conditions.append(RecognitionResult.branch_id == principal.branch_id)
    total = await session.scalar(select(func.count()).select_from(RecognitionResult).where(*conditions)) or 0
    rows = await session.scalars(
        select(RecognitionResult)
        .where(*conditions)
        .order_by(RecognitionResult.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        SightingOut(
            result_id=r.id,
            plate=r.final_text,
            confidence=r.confidence,
            decision=r.decision,
            review_status=r.review_status,
            seen_at=r.created_at,
        )
        for r in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)
