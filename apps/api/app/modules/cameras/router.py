"""Camera registry. Streams are read by the camera service (``app.camera.worker``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

import anyio
from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy import select

from app.camera.source import probe
from app.core.deps import Allowed, Principal, SessionDep, SettingsDep, audit, not_found
from app.core.errors import AppError
from app.core.security import decrypt_secret, encrypt_secret
from app.modules.cameras.models import Camera
from app.modules.identity.permissions import Permission
from app.modules.identity.router import commit_unique, org_branch

router = APIRouter(prefix="/cameras", tags=["cameras"])


def _stream_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises for a non-numeric port
    except ValueError:
        raise ValueError("not a valid stream URL") from None
    if parts.scheme not in {"rtsp", "rtsps", "http", "https"} or not parts.hostname:
        raise ValueError("stream URL must be rtsp(s):// or http(s):// with a host")
    return value


StreamUrl = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_stream_url)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Location = Annotated[str, StringConstraints(max_length=500)]
Direction = Literal["in", "out", "both"]


class CameraIn(BaseModel):
    branch_id: uuid.UUID
    name: Name
    location: Location | None = None
    direction: Direction = "both"
    stream_url: StreamUrl | None = None


class CameraPatch(BaseModel):
    name: Name | None = None
    location: Location | None = None
    direction: Direction | None = None
    stream_url: StreamUrl | None = None
    is_active: bool | None = None


class CameraOut(BaseModel):
    """The stream URL and its credentials are write-only."""

    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    location: str | None
    direction: Direction
    stream_address: str | None
    has_stream: bool
    is_active: bool
    connection: str
    last_seen_at: datetime | None
    created_at: datetime


def _out(c: Camera) -> CameraOut:
    return CameraOut(
        id=c.id,
        branch_id=c.branch_id,
        name=c.name,
        location=c.location,
        direction=c.direction,  # type: ignore[arg-type]
        stream_address=c.stream_address,
        has_stream=c.stream_url_encrypted is not None,
        is_active=c.is_active,
        created_at=c.created_at,
        connection=c.connection,
        last_seen_at=c.last_seen_at,
    )


def _set_stream(camera: Camera, settings, url: str | None) -> None:
    if url is None:
        camera.stream_url_encrypted = camera.stream_address = None
        return
    parts = urlsplit(url)
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    camera.stream_address = f"{parts.scheme}://{host}{f':{parts.port}' if parts.port else ''}"[:300]
    camera.stream_url_encrypted = encrypt_secret(settings, url)


async def org_camera(session, principal: Principal, camera_id: uuid.UUID) -> Camera:
    camera = await session.scalar(
        select(Camera).where(Camera.id == camera_id, Camera.organization_id == principal.organization_id)
    )
    if camera is None or (principal.branch_id and camera.branch_id != principal.branch_id):
        raise not_found("Camera")
    return camera


@router.get("", response_model=list[CameraOut])
async def list_cameras(
    session: SessionDep,
    principal: Allowed(Permission.CAMERA_READ),
    branch_id: uuid.UUID | None = None,
):
    stmt = select(Camera).where(Camera.organization_id == principal.organization_id)
    if principal.branch_id:
        stmt = stmt.where(Camera.branch_id == principal.branch_id)
    if branch_id:
        stmt = stmt.where(Camera.branch_id == branch_id)
    return [_out(c) for c in await session.scalars(stmt.order_by(Camera.name))]


@router.get("/{camera_id}", response_model=CameraOut)
async def get_camera(session: SessionDep, principal: Allowed(Permission.CAMERA_READ), camera_id: uuid.UUID):
    return _out(await org_camera(session, principal, camera_id))


@router.post("", response_model=CameraOut, status_code=201)
async def create_camera(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: Allowed(Permission.CAMERA_WRITE),
    body: CameraIn,
):
    branch = await org_branch(session, principal, body.branch_id)
    camera = Camera(
        id=uuid.uuid4(),
        organization_id=principal.organization_id,
        branch_id=branch.id,
        name=body.name,
        location=body.location,
        direction=body.direction,
    )
    _set_stream(camera, settings, body.stream_url)
    session.add(camera)
    audit(
        session,
        request,
        "camera.created",
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type="camera",
        target_id=camera.id,
    )
    await commit_unique(session, "This branch already has a camera with that name")
    await session.refresh(camera)
    return _out(camera)


@router.patch("/{camera_id}", response_model=CameraOut)
async def update_camera(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: Allowed(Permission.CAMERA_WRITE),
    camera_id: uuid.UUID,
    body: CameraPatch,
):
    camera = await org_camera(session, principal, camera_id)
    changes = body.model_dump(exclude_unset=True)
    if any(k in changes and changes[k] is None for k in ("name", "direction", "is_active")):
        raise AppError("invalid_request", "name, direction and is_active cannot be null", status_code=422)
    fields = sorted(changes)
    if "stream_url" in changes:
        _set_stream(camera, settings, changes.pop("stream_url"))
    for key, value in changes.items():
        setattr(camera, key, value)
    audit(
        session,
        request,
        "camera.updated",
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type="camera",
        target_id=camera.id,
        details={"fields": fields},  # names only: values may hold credentials
    )
    await commit_unique(session, "This branch already has a camera with that name")
    await session.refresh(camera)
    return _out(camera)


class ProbeOut(BaseModel):
    ok: bool
    width: int | None = None
    height: int | None = None


@router.post("/{camera_id}/test", response_model=ProbeOut)
async def test_camera(
    session: SessionDep,
    settings: SettingsDep,
    principal: Allowed(Permission.CAMERA_WRITE),
    camera_id: uuid.UUID,
):
    """Open the stream once and read a frame."""
    camera = await org_camera(session, principal, camera_id)
    url = decrypt_secret(settings, camera.stream_url_encrypted) if camera.stream_url_encrypted else None
    if url is None:
        raise AppError("no_stream", "This camera has no usable stream URL", status_code=409)
    size = await anyio.to_thread.run_sync(probe, url)
    return ProbeOut(ok=False) if size is None else ProbeOut(ok=True, width=size[0], height=size[1])
