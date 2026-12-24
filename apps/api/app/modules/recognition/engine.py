"""Process-wide recognition engine: models are loaded once per worker process and reused."""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from ai.detection import DetectorConfig
from ai.errors import ModelUnavailableError
from ai.models import YOLOV3_CFG, YOLOV3_WEIGHTS
from ai.ocr import OcrConfig
from ai.pipelines import ConfidencePolicy, EngineSettings, RecognitionPipeline, build_pipeline
from app.core.config import Settings

log = logging.getLogger(__name__)

_RETRY_AFTER_FAILURE_S = 60.0

_lock = threading.Lock()
_pipeline: RecognitionPipeline | None = None
_last_error: str | None = None
_last_failure_at: float = 0.0


_DIRECTORIES = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\\/\s:'\"]+)+[\\/]")


def public_message(message: str) -> str:
    """Error text safe for API clients: server folders are removed, file names stay (logs keep both)."""
    return _DIRECTORIES.sub("", message)


def engine_settings(settings: Settings) -> EngineSettings:
    return EngineSettings(
        detector_backend=settings.detector_backend,
        detector_cfg=settings.detector_cfg or YOLOV3_CFG,
        detector_weights=settings.detector_weights or YOLOV3_WEIGHTS,
        detector_onnx_layout=settings.detector_onnx_layout,
        detector=DetectorConfig(
            confidence_threshold=settings.detector_confidence,
            iou_threshold=settings.detector_iou,
            input_size=settings.detector_input_size,
        ),
        ocr_model=settings.ocr_model,
        ocr_cache_dir=settings.ocr_cache_dir,
        ocr=OcrConfig(resize_mode=settings.ocr_resize_mode),
        device=settings.inference_device,
        policy=ConfidencePolicy(auto_accept_at=settings.policy_auto_accept, review_at=settings.policy_review),
    )


def get_pipeline(settings: Settings) -> RecognitionPipeline:
    """Return the loaded pipeline, loading it on first use.

    A load failure is cached for a minute so a missing model does not trigger a reload attempt
    (and its cost) on every request; after that the next request retries, e.g. once weights are in place.
    """
    global _pipeline, _last_error, _last_failure_at
    if _pipeline is not None:
        return _pipeline
    with _lock:
        if _pipeline is not None:
            return _pipeline
        if _last_error and time.monotonic() - _last_failure_at < _RETRY_AFTER_FAILURE_S:
            raise ModelUnavailableError(_last_error)
        try:
            _pipeline = build_pipeline(engine_settings(settings))
            _last_error = None
            return _pipeline
        except ModelUnavailableError as exc:
            _last_error, _last_failure_at = str(exc), time.monotonic()
            log.error("Recognition engine unavailable", extra={"error": _last_error})
            raise


def engine_status(settings: Settings, *, load: bool = False) -> dict[str, Any]:
    """Describe the engine in this process. With ``load=True`` an unloaded engine is loaded first."""
    if load:
        try:
            get_pipeline(settings)
        except ModelUnavailableError:
            pass
    pipeline = _pipeline
    if pipeline is None:
        return {"loaded": False, "error": public_message(_last_error or ""), "detector": None, "ocr": None}
    return {
        "loaded": True,
        "error": None,
        "detector": _describe(pipeline.detector.info),
        "ocr": _describe(pipeline.ocr.info),
    }


def _describe(info: Any) -> dict[str, Any]:
    return {
        "name": info.name,
        "version": info.version,
        "framework": info.framework,
        "sha256": info.sha256,
        "details": dict(info.metadata),
    }


def set_pipeline(pipeline: RecognitionPipeline | None) -> None:
    """Install a pipeline explicitly (tests, or embedding the engine in another process)."""
    global _pipeline, _last_error, _last_failure_at
    with _lock:
        _pipeline, _last_error, _last_failure_at = pipeline, None, 0.0
