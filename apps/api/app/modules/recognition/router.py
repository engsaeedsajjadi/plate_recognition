"""Recognition endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.responses import Response as RawResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.deps import (
    Allowed,
    IdentityDep,
    Principal,
    SessionDep,
    SettingsDep,
    audit,
)
from app.core.errors import AppError, ErrorResponse
from app.modules.cameras.router import org_camera
from app.modules.identity.permissions import Permission
from app.modules.identity.router import org_branch
from app.modules.recognition import service
from app.modules.recognition.engine import engine_status
from app.modules.recognition.models import RecognitionResult, RecognitionRun
from app.modules.recognition.schemas import (
    BoxOut,
    EngineStatusOut,
    ImageOut,
    ModelVersionOut,
    Page,
    ResultDetailOut,
    ResultOut,
    ReviewIn,
    ReviewOut,
    RunError,
    RunOut,
    ValidationOut,
)
from app.services.storage import ObjectNotFoundError, Storage


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


router = APIRouter(
    prefix="/recognition",
    tags=["recognition"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)

StorageDep = Annotated[Storage, Depends(get_storage)]
Reader = Allowed(Permission.RECOGNITION_READ)
Submitter = Allowed(Permission.RECOGNITION_SUBMIT)
Reviewer = Allowed(Permission.RECOGNITION_REVIEW)


def _scope(principal: Principal) -> service.Scope:
    return service.Scope(principal.organization_id, principal.branch_id)


# --- mapping -------------------------------------------------------------------------------------


def _result_out(request: Request, r: RecognitionResult) -> dict:
    prefix = request.app.state.settings.api_prefix
    return {
        "id": r.id,
        "run_id": r.run_id,
        "plate_index": r.plate_index,
        "box": BoxOut(x1=r.box_x1, y1=r.box_y1, x2=r.box_x2, y2=r.box_y2),
        "crop_url": f"{prefix}/recognition/results/{r.id}/crop",
        "detection_confidence": r.detection_confidence,
        "ocr_confidence": r.ocr_confidence,
        "validation_score": r.validation_score,
        "confidence": r.confidence,
        "raw_text": r.raw_text,
        "normalized_text": r.normalized_text,
        "display_text": r.display_text,
        "validation": ValidationOut(
            status=r.validation_status,
            format=r.plate_format,
            category=r.plate_category,
            parts=r.plate_parts,
            issues=r.validation_issues,
        ),
        "decision": r.decision,
        "review_status": r.review_status,
        "corrected_text": r.corrected_text,
        "final_text": r.final_text,
        "created_at": r.created_at,
    }


def _run_out(request: Request, run: RecognitionRun) -> RunOut:
    prefix = request.app.state.settings.api_prefix
    return RunOut(
        id=run.id,
        status=run.status,  # type: ignore[arg-type]
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
        image=ImageOut(
            width=run.width,
            height=run.height,
            content_type=run.content_type,
            sha256=run.image_sha256,
            url=f"{prefix}/recognition/jobs/{run.id}/image",
        ),
        quality=run.quality,
        timings_ms=run.timings_ms,
        processing_duration_ms=run.processing_duration_ms,
        error=RunError(code=run.error_code, message=run.error_message) if run.error_code else None,
        detector=ModelVersionOut.model_validate(run.detector_version) if run.detector_version else None,
        ocr=ModelVersionOut.model_validate(run.ocr_version) if run.ocr_version else None,
        results=[ResultOut(**_result_out(request, r)) for r in run.results],
    )


# --- submission ----------------------------------------------------------------------------------


async def _read_upload(file: UploadFile, settings: Settings) -> bytes:
    data = await file.read(settings.upload_max_bytes + 1)
    if len(data) > settings.upload_max_bytes:
        raise AppError(
            "file_too_large", f"The file exceeds {settings.upload_max_bytes} bytes", status_code=413
        )
    return data


async def _origin(
    session: AsyncSession, principal: Principal, branch_id: uuid.UUID | None, camera_id: uuid.UUID | None
) -> service.Origin:
    """Resolve branch and camera inside the caller's organisation and branch scope."""
    if camera_id:
        camera = await org_camera(session, principal, camera_id)
        if branch_id and branch_id != camera.branch_id:
            raise AppError("invalid_request", "The camera is not in this branch", status_code=422)
        branch_id = camera.branch_id
    elif branch_id:
        await org_branch(session, principal, branch_id)
    else:
        branch_id = principal.branch_id
    return service.Origin(principal.organization_id, branch_id, camera_id, principal.user_id)


async def _submit(
    request: Request,
    session: AsyncSession,
    principal: Principal,
    file: UploadFile,
    branch_id: uuid.UUID | None,
    camera_id: uuid.UUID | None,
) -> RecognitionRun:
    state = request.app.state
    origin = await _origin(session, principal, branch_id, camera_id)
    data = await _read_upload(file, state.settings)
    return await service.create_run(session, state.storage, state.settings, data, file.filename, origin)


def _dispatch_to_worker(request: Request, run_id: uuid.UUID) -> None:
    request.app.state.celery.send_task("recognition.process_run", args=[str(run_id)])


@router.post(
    "/image",
    response_model=RunOut,
    status_code=status.HTTP_200_OK,
    summary="Recognise plates in one image and wait for the result",
    responses={
        202: {"model": RunOut, "description": "Still processing after the wait time; poll the job"},
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
    },
)
async def recognize_image(
    request: Request,
    response: Response,
    session: SessionDep,
    principal: Submitter,
    file: Annotated[UploadFile, File()],
    branch_id: uuid.UUID | None = None,
    camera_id: uuid.UUID | None = None,
) -> RunOut:
    state = request.app.state
    run = await _submit(request, session, principal, file, branch_id, camera_id)
    if state.settings.recognition_execution == "inline":
        await service.process_run(state.db.sessionmaker, state.storage, state.settings, run.id)
    else:
        _dispatch_to_worker(request, run.id)
        await service.wait_for_run(state.db.sessionmaker, run.id, state.settings.recognition_wait_s)
    run = await service.get_run(session, run.id, _scope(principal))
    if run.status not in service.TERMINAL_STATUSES:
        response.status_code = status.HTTP_202_ACCEPTED
    return _run_out(request, run)


@router.post(
    "/jobs",
    response_model=RunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue an image for recognition and return immediately",
    responses={413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}},
)
async def create_job(
    request: Request,
    session: SessionDep,
    principal: Submitter,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
    branch_id: uuid.UUID | None = None,
    camera_id: uuid.UUID | None = None,
) -> RunOut:
    state = request.app.state
    run = await _submit(request, session, principal, file, branch_id, camera_id)
    if state.settings.recognition_execution == "inline":
        background.add_task(service.process_run, state.db.sessionmaker, state.storage, state.settings, run.id)
    else:
        _dispatch_to_worker(request, run.id)
    return _run_out(request, await service.get_run(session, run.id, _scope(principal)))


@router.get("/jobs/{job_id}", response_model=RunOut, summary="Job status and results")
async def get_job(request: Request, session: SessionDep, principal: Reader, job_id: uuid.UUID) -> RunOut:
    return _run_out(request, await service.get_run(session, job_id, _scope(principal)))


# --- results -------------------------------------------------------------------------------------


@router.get("/results", response_model=Page[ResultOut], summary="Search recognition results")
async def list_results(
    request: Request,
    session: SessionDep,
    principal: Reader,
    plate: Annotated[
        str | None, Query(max_length=32, description="Substring of the plate (any digit script)")
    ] = None,
    decision: Literal["auto_accept", "review", "reject"] | None = None,
    review_status: Literal["none", "pending", "confirmed", "corrected", "rejected"] | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000_000)] = 0,
) -> Page[ResultOut]:
    items, total = await service.list_results(
        session,
        service.ResultFilters(plate, decision, review_status, created_from, created_to, limit, offset),
        _scope(principal),
    )
    return Page(
        items=[ResultOut(**_result_out(request, r)) for r in items], total=total, limit=limit, offset=offset
    )


@router.get(
    "/results/{result_id}", response_model=ResultDetailOut, summary="One result with its review history"
)
async def get_result(
    request: Request, session: SessionDep, principal: Reader, result_id: uuid.UUID
) -> ResultDetailOut:
    result = await service.get_result(session, result_id, _scope(principal), with_reviews=True)
    return ResultDetailOut(
        **_result_out(request, result), reviews=[ReviewOut.model_validate(r) for r in result.reviews]
    )


@router.post(
    "/results/{result_id}/review",
    response_model=ResultDetailOut,
    summary="Confirm, correct or reject a recognition result",
    responses={422: {"model": ErrorResponse}},
)
async def review(
    request: Request,
    session: SessionDep,
    principal: Reviewer,
    identity: IdentityDep,
    result_id: uuid.UUID,
    body: ReviewIn,
) -> ResultDetailOut:
    audit(
        session,
        request,
        "recognition.reviewed",
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type="recognition_result",
        target_id=result_id,
        details={"action": body.action},
    )
    result = await service.review_result(
        session,
        result_id,
        _scope(principal),
        action=body.action,
        reviewer=identity.user.email,
        reviewer_id=principal.user_id,
        corrected_text=body.corrected_text,
        reason=body.reason,
    )
    return ResultDetailOut(
        **_result_out(request, result), reviews=[ReviewOut.model_validate(r) for r in result.reviews]
    )


# --- media ---------------------------------------------------------------------------------------


async def _media(storage: Storage, key: str, content_type: str) -> RawResponse:
    try:
        data = await anyio.to_thread.run_sync(storage.get, key)
    except ObjectNotFoundError as exc:
        raise AppError("not_found", "Media not found", status_code=404) from exc
    return RawResponse(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "private, max-age=3600", "Content-Security-Policy": "default-src 'none'"},
    )


@router.get("/jobs/{job_id}/image", response_class=RawResponse, summary="Original image of a job")
async def job_image(
    session: SessionDep, storage: StorageDep, principal: Reader, job_id: uuid.UUID
) -> RawResponse:
    run = await service.get_run(session, job_id, _scope(principal))
    return await _media(storage, run.image_key, run.content_type)


@router.get("/results/{result_id}/crop", response_class=RawResponse, summary="Plate crop of a result")
async def result_crop(
    session: SessionDep, storage: StorageDep, principal: Reader, result_id: uuid.UUID
) -> RawResponse:
    result = await service.get_result(session, result_id, _scope(principal))
    return await _media(storage, result.crop_key, "image/jpeg")


# --- engine --------------------------------------------------------------------------------------


@router.get("/engine", response_model=EngineStatusOut, summary="Recognition engine and model status")
async def get_engine_status(
    request: Request, response: Response, settings: SettingsDep, _: Reader
) -> EngineStatusOut:
    if settings.recognition_execution == "inline":
        info = await anyio.to_thread.run_sync(lambda: engine_status(settings, load=True))
        return EngineStatusOut(execution="inline", reachable=True, **info)

    celery = request.app.state.celery

    def ask_worker() -> dict | None:
        try:
            return celery.send_task("recognition.engine_status").get(
                timeout=settings.health_check_timeout_s * 5
            )
        except Exception:
            return None

    info = await anyio.to_thread.run_sync(ask_worker)
    if info is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return EngineStatusOut(
            execution="worker",
            reachable=False,
            loaded=False,
            error="no worker answered",
            detector=None,
            ocr=None,
        )
    return EngineStatusOut(execution="worker", reachable=True, **info)
