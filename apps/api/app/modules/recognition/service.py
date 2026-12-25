"""Recognition use cases: submit an image, process a run, query results, review a result."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import anyio
import cv2
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from ai.errors import ModelUnavailableError
from ai.pipelines import ImageRecognition
from ai.preprocessing import ImageDecodeError, decode_image
from ai.types import ModelInfo
from ai.validation import PlateValidator, normalize_plate_text
from app.core.config import Settings
from app.core.errors import AppError
from app.modules.recognition.engine import get_pipeline, public_message
from app.modules.recognition.models import ModelVersion, RecognitionResult, RecognitionReview, RecognitionRun
from app.services.storage import Storage

log = logging.getLogger(__name__)

_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/bmp": ".bmp"}
_DECODE_ERROR_STATUS = {"file_too_large": 413, "image_too_large": 413, "unsupported_type": 415}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
TERMINAL_STATUSES = frozenset({"completed", "failed"})


def _now() -> datetime:
    return datetime.now(UTC)


def sanitize_filename(name: str | None) -> str | None:
    if not name:
        return None
    base = os.path.basename(name.replace("\\", "/"))
    return _CONTROL.sub("", base)[:255] or None


# --- submission ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Origin:
    """Who submitted an image and where it belongs."""

    organization_id: uuid.UUID
    branch_id: uuid.UUID | None
    camera_id: uuid.UUID | None
    user_id: uuid.UUID | None


async def create_run(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    data: bytes,
    filename: str | None,
    origin: Origin,
) -> RecognitionRun:
    """Validate and store an uploaded image and create a queued run."""
    try:
        image, mime = await anyio.to_thread.run_sync(
            lambda: decode_image(
                data, max_bytes=settings.upload_max_bytes, max_pixels=settings.upload_max_pixels
            )
        )
    except ImageDecodeError as exc:
        raise AppError(exc.code, str(exc), status_code=_DECODE_ERROR_STATUS.get(exc.code, 422)) from exc

    run_id = uuid.uuid4()
    now = _now()
    key = f"recognition/{origin.organization_id}/{now:%Y/%m/%d}/{run_id}/original{_EXTENSIONS[mime]}"
    await anyio.to_thread.run_sync(storage.put, key, data)

    run = RecognitionRun(
        id=run_id,
        organization_id=origin.organization_id,
        branch_id=origin.branch_id,
        camera_id=origin.camera_id,
        submitted_by=origin.user_id,
        status="queued",
        source="upload",
        original_filename=sanitize_filename(filename),
        content_type=mime,
        image_sha256=hashlib.sha256(data).hexdigest(),
        image_key=key,
        width=int(image.shape[1]),
        height=int(image.shape[0]),
    )
    session.add(run)
    await session.commit()
    log.info("Recognition run created", extra={"run_id": str(run_id), "bytes": len(data)})
    return run


async def save_camera_recognition(
    session: AsyncSession,
    storage: Storage,
    origin: Origin,
    frame: np.ndarray,
    recognition: ImageRecognition,
) -> RecognitionRun:
    """Keep the evidence frame and reading of a camera passage, so it can be reviewed. No commit."""
    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("could not encode camera frame")
    data = encoded.tobytes()
    run_id = uuid.uuid4()
    now = _now()
    key = f"recognition/{origin.organization_id}/{now:%Y/%m/%d}/{run_id}/original.jpg"
    await anyio.to_thread.run_sync(storage.put, key, data)
    run = RecognitionRun(
        id=run_id,
        organization_id=origin.organization_id,
        branch_id=origin.branch_id,
        camera_id=origin.camera_id,
        status="processing",
        source="camera",
        content_type="image/jpeg",
        image_sha256=hashlib.sha256(data).hexdigest(),
        image_key=key,
        width=int(frame.shape[1]),
        height=int(frame.shape[0]),
        started_at=now,
    )
    session.add(run)
    await session.flush()
    await _persist(session, storage, run, recognition)
    await session.flush()
    return run


# --- processing ----------------------------------------------------------------------------------


def analyze(settings: Settings, data: bytes) -> ImageRecognition:
    """CPU-bound: decode and run the pipeline (call from a worker thread or a Celery worker)."""
    image, _ = decode_image(data, max_bytes=settings.upload_max_bytes, max_pixels=settings.upload_max_pixels)
    return get_pipeline(settings).run(image)


async def _model_version_id(session: AsyncSession, info: ModelInfo) -> uuid.UUID:
    stmt = (
        insert(ModelVersion)
        .values(
            id=uuid.uuid4(),
            kind=info.kind,
            name=info.name,
            version=info.version,
            framework=info.framework,
            sha256=info.sha256,
            details=dict(info.metadata),
            first_seen_at=_now(),
        )
        .on_conflict_do_nothing(index_elements=["kind", "name", "version"])
    )
    await session.execute(stmt)
    return (
        await session.execute(
            select(ModelVersion.id).where(
                ModelVersion.kind == info.kind,
                ModelVersion.name == info.name,
                ModelVersion.version == info.version,
            )
        )
    ).scalar_one()


def initial_review_status(decision: str) -> str:
    return "pending" if decision == "review" else "none"


async def _persist(
    session: AsyncSession, storage: Storage, run: RecognitionRun, rec: ImageRecognition
) -> None:
    run.detector_version_id = await _model_version_id(session, rec.detector)
    run.ocr_version_id = await _model_version_id(session, rec.ocr)
    prefix = run.image_key.rsplit("/", 1)[0]
    for plate in rec.plates:
        ok, encoded = cv2.imencode(".jpg", plate.crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            raise RuntimeError("could not encode plate crop")
        crop_key = f"{prefix}/plate-{plate.index}.jpg"
        await anyio.to_thread.run_sync(storage.put, crop_key, encoded.tobytes())
        v = plate.validation
        session.add(
            RecognitionResult(
                run_id=run.id,
                organization_id=run.organization_id,
                branch_id=run.branch_id,
                plate_index=plate.index,
                box_x1=plate.box.x1,
                box_y1=plate.box.y1,
                box_x2=plate.box.x2,
                box_y2=plate.box.y2,
                crop_key=crop_key,
                deskew_angle=plate.deskew_angle,
                detection_confidence=plate.detection_confidence,
                ocr_confidence=plate.ocr_confidence,
                validation_score=v.score,
                confidence=plate.confidence,
                raw_text=v.raw_text[:64],
                normalized_text=v.normalized_text[:64],
                display_text=v.display_text[:64],
                validation_status=v.status,
                plate_format=v.format_name,
                plate_category=v.category,
                plate_parts=dict(v.parts),
                validation_issues=list(v.issues),
                decision=plate.decision,
                review_status=initial_review_status(plate.decision),
                final_text=v.normalized_text[:64],
            )
        )
    run.quality = rec.quality.as_dict()
    run.timings_ms = rec.timings_ms
    run.processing_duration_ms = rec.processing_duration_ms
    run.status = "completed"
    run.completed_at = _now()


async def process_run(
    sessionmaker: async_sessionmaker[AsyncSession], storage: Storage, settings: Settings, run_id: uuid.UUID
) -> str:
    """Process a queued run end to end. Idempotent: a run that is not queued is left untouched.

    Returns the final status. Failures are recorded on the run, not raised.
    """
    async with sessionmaker() as session:
        claimed = await session.execute(
            RecognitionRun.__table__.update()
            .where(RecognitionRun.id == run_id, RecognitionRun.status == "queued")
            .values(status="processing", started_at=_now())
            .returning(RecognitionRun.id)
        )
        await session.commit()
        if claimed.first() is None:
            log.info("Run not claimable (missing or already processed)", extra={"run_id": str(run_id)})
            current = await session.get(RecognitionRun, run_id)
            return current.status if current else "missing"

        run = await session.get(RecognitionRun, run_id)
        assert run is not None
        try:
            data = await anyio.to_thread.run_sync(storage.get, run.image_key)
            recognition = await anyio.to_thread.run_sync(analyze, settings, data)
            await _persist(session, storage, run, recognition)
            await session.commit()
            log.info(
                "Recognition run completed", extra={"run_id": str(run_id), "plates": len(recognition.plates)}
            )
        except Exception as exc:
            await session.rollback()
            code = "engine_unavailable" if isinstance(exc, ModelUnavailableError) else "processing_error"
            if code == "processing_error":
                log.exception("Recognition run failed", extra={"run_id": str(run_id)})
            else:
                log.error("Recognition engine unavailable", extra={"run_id": str(run_id), "error": str(exc)})
            run = await session.get(RecognitionRun, run_id)
            assert run is not None
            run.status = "failed"
            run.error_code = code
            # Engine errors are configuration problems the operator must see; other errors stay internal.
            run.error_message = (
                public_message(str(exc))[:2000] if code == "engine_unavailable" else "Processing failed"
            )
            run.completed_at = _now()
            await session.commit()
        return run.status


async def wait_for_run(
    sessionmaker: async_sessionmaker[AsyncSession], run_id: uuid.UUID, timeout_s: float
) -> str:
    """Poll until the run reaches a terminal status or the timeout passes. Returns the last status."""
    deadline = asyncio.get_running_loop().time() + timeout_s
    delay = 0.1
    while True:
        async with sessionmaker() as session:
            status = (
                await session.execute(select(RecognitionRun.status).where(RecognitionRun.id == run_id))
            ).scalar_one()
        if status in TERMINAL_STATUSES or asyncio.get_running_loop().time() >= deadline:
            return status
        await asyncio.sleep(delay)
        delay = min(delay * 1.5, 1.0)


# --- queries -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """Tenant filter applied to every read and review."""

    organization_id: uuid.UUID
    branch_id: uuid.UUID | None = None

    def conditions(self, model: type[RecognitionRun] | type[RecognitionResult]) -> list:
        found = [model.organization_id == self.organization_id]
        if self.branch_id is not None:
            found.append(model.branch_id == self.branch_id)
        return found


async def get_run(session: AsyncSession, run_id: uuid.UUID, scope: Scope) -> RecognitionRun:
    run = await session.scalar(
        select(RecognitionRun)
        .where(RecognitionRun.id == run_id, *scope.conditions(RecognitionRun))
        .options(
            selectinload(RecognitionRun.results),
            selectinload(RecognitionRun.detector_version),
            selectinload(RecognitionRun.ocr_version),
        )
        .execution_options(populate_existing=True)
    )
    if run is None:
        raise AppError("not_found", "Recognition job not found", status_code=404)
    return run


async def get_result(
    session: AsyncSession, result_id: uuid.UUID, scope: Scope, *, with_reviews: bool = False
) -> RecognitionResult:
    stmt = select(RecognitionResult).where(
        RecognitionResult.id == result_id, *scope.conditions(RecognitionResult)
    )
    if with_reviews:
        stmt = stmt.options(selectinload(RecognitionResult.reviews))
    result = await session.scalar(stmt.execution_options(populate_existing=True))
    if result is None:
        raise AppError("not_found", "Recognition result not found", status_code=404)
    return result


@dataclass(frozen=True)
class ResultFilters:
    plate: str | None = None
    decision: str | None = None
    review_status: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    limit: int = 50
    offset: int = 0


async def list_results(
    session: AsyncSession, filters: ResultFilters, scope: Scope
) -> tuple[list[RecognitionResult], int]:
    conditions = scope.conditions(RecognitionResult)
    if filters.plate:
        plate = normalize_plate_text(filters.plate)
        # match the original reading or a reviewer's correction
        conditions.append(
            (RecognitionResult.final_text.contains(plate, autoescape=True))
            | (RecognitionResult.normalized_text.contains(plate, autoescape=True))
        )
    if filters.decision:
        conditions.append(RecognitionResult.decision == filters.decision)
    if filters.review_status:
        conditions.append(RecognitionResult.review_status == filters.review_status)
    if filters.created_from:
        conditions.append(RecognitionResult.created_at >= filters.created_from)
    if filters.created_to:
        conditions.append(RecognitionResult.created_at < filters.created_to)

    total = await session.scalar(select(func.count()).select_from(RecognitionResult).where(*conditions)) or 0
    rows = await session.scalars(
        select(RecognitionResult)
        .where(*conditions)
        .order_by(RecognitionResult.created_at.desc(), RecognitionResult.plate_index)
        .limit(filters.limit)
        .offset(filters.offset)
    )
    return list(rows), total


# --- review --------------------------------------------------------------------------------------

_NEW_STATUS = {"confirm": "confirmed", "correct": "corrected", "reject": "rejected"}


async def review_result(
    session: AsyncSession,
    result_id: uuid.UUID,
    scope: Scope,
    *,
    action: str,
    reviewer: str,
    reviewer_id: uuid.UUID,
    corrected_text: str | None,
    reason: str | None,
) -> RecognitionResult:
    """Record a review. The original OCR output is never modified; history is append-only."""
    result = await session.scalar(
        select(RecognitionResult)
        .where(RecognitionResult.id == result_id, *scope.conditions(RecognitionResult))
        .with_for_update()
    )
    if result is None:
        raise AppError("not_found", "Recognition result not found", status_code=404)

    normalized_correction: str | None = None
    if action == "correct":
        normalized_correction = normalize_plate_text(corrected_text or "")
        validation = PlateValidator().validate(normalized_correction)
        if validation.status == "unknown":
            raise AppError(
                "invalid_plate",
                "The corrected plate does not match any registered plate format",
                status_code=422,
                details={"normalized": normalized_correction, "issues": list(validation.issues)},
            )

    review = RecognitionReview(
        result_id=result.id,
        action=action,
        previous_status=result.review_status,
        new_status=_NEW_STATUS[action],
        previous_text=result.final_text,
        corrected_text=normalized_correction,
        reason=reason,
        reviewer=reviewer,
        reviewer_id=reviewer_id,
        created_at=_now(),
    )
    session.add(review)
    result.review_status = _NEW_STATUS[action]
    if action == "correct":
        result.corrected_text = normalized_correction
        result.final_text = normalized_correction  # type: ignore[assignment]
    elif action == "confirm":
        result.corrected_text = None
        result.final_text = result.normalized_text
    await session.commit()
    log.info("Recognition result reviewed", extra={"result_id": str(result_id), "action": action})
    return await get_result(session, result_id, scope, with_reviews=True)
