"""Build a pipeline from plain configuration. Called once per worker process."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ai.detection.base import DetectorConfig, PlateDetector
from ai.models import YOLOV3_CFG, YOLOV3_WEIGHTS
from ai.ocr.base import OcrConfig, PlateOcr
from ai.pipelines.image import ConfidencePolicy, PipelineConfig, RecognitionPipeline


@dataclass(frozen=True)
class EngineSettings:
    detector_backend: Literal["darknet", "onnx"] = "darknet"
    detector_cfg: Path = YOLOV3_CFG
    detector_weights: Path = YOLOV3_WEIGHTS
    """Darknet: the .weights file. ONNX: the .onnx file."""
    detector_onnx_layout: Literal["yolov8", "yolov5"] = "yolov8"
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    ocr_provider: Literal["hezar"] = "hezar"
    ocr_model: str = "hezarai/crnn-fa-64x256-license-plate-recognition"
    ocr_cache_dir: str | None = None
    ocr: OcrConfig = field(default_factory=OcrConfig)
    device: Literal["cpu", "cuda"] = "cpu"
    policy: ConfidencePolicy = field(default_factory=ConfidencePolicy)
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)


def build_detector(settings: EngineSettings) -> PlateDetector:
    if settings.detector_backend == "onnx":
        from ai.detection.onnx import OnnxYoloDetector

        return OnnxYoloDetector(
            settings.detector_weights,
            settings.detector,
            layout=settings.detector_onnx_layout,
            device=settings.device,
        )
    from ai.detection.darknet import DarknetOpenCVDetector

    return DarknetOpenCVDetector(
        settings.detector_cfg, settings.detector_weights, settings.detector, device=settings.device
    )


def build_ocr(settings: EngineSettings) -> PlateOcr:
    from ai.ocr.hezar import HezarCrnnOcr

    return HezarCrnnOcr(
        settings.ocr_model, settings.ocr, device=settings.device, cache_dir=settings.ocr_cache_dir
    )


def build_pipeline(settings: EngineSettings) -> RecognitionPipeline:
    """Load both models. Raises :class:`ai.errors.ModelUnavailableError` if either is unavailable."""
    return RecognitionPipeline(
        build_detector(settings), build_ocr(settings), policy=settings.policy, config=settings.pipeline
    )
