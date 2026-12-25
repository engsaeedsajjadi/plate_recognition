"""Single-image recognition pipeline.

decode → quality → detect → crop → deskew → (enhance) → OCR (batched) → normalise → validate → confidence.
Persistence and event publishing are done by the caller (API/worker), not here.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from ai.detection.base import PlateDetector
from ai.ocr.base import PlateOcr
from ai.preprocessing import ImageQuality, assess_quality, crop_with_padding, deskew, enhance_contrast
from ai.types import BoundingBox, ModelInfo
from ai.validation import PlateValidation, PlateValidator

log = logging.getLogger(__name__)

Decision = Literal["auto_accept", "review", "reject"]


@dataclass(frozen=True, slots=True)
class ConfidencePolicy:
    """Maps a combined confidence to a processing decision.

    ``auto_accept`` only means *eligible for automatic processing*; it is never an identity guarantee
    and never by itself authorises physical access (that is the access engine's decision).
    """

    auto_accept_at: float = 0.85
    review_at: float = 0.50

    def __post_init__(self) -> None:
        if not 0 <= self.review_at <= self.auto_accept_at <= 1:
            raise ValueError("require 0 <= review_at <= auto_accept_at <= 1")

    def combine(self, detection: float, ocr: float | None, validation: float) -> float:
        """Product of the three signals; an OCR provider without a score contributes 0.5 (unknown)."""
        return detection * (ocr if ocr is not None else 0.5) * validation

    def decide(self, confidence: float, validation: PlateValidation) -> Decision:
        if not validation.normalized_text:
            return "reject"
        if confidence >= self.auto_accept_at and validation.status == "valid":
            return "auto_accept"
        if confidence >= self.review_at or validation.status != "unknown":
            # Anything that looks like a plate but is not certain goes to a human.
            return "review"
        return "reject"


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    crop_padding: float = 0.05
    deskew: bool = False
    """Off: on the sample photos in-plane rotation lowered OCR accuracy (scripts/ocr_check.py)."""
    enhance_contrast: bool = False
    max_plates: int = 10


@dataclass(slots=True)
class PlateRecognition:
    index: int
    box: BoundingBox
    detection_confidence: float
    ocr_confidence: float | None
    validation: PlateValidation
    confidence: float
    decision: Decision
    crop: np.ndarray = field(repr=False)
    deskew_angle: float = 0.0

    @property
    def raw_text(self) -> str:
        return self.validation.raw_text

    @property
    def normalized_text(self) -> str:
        return self.validation.normalized_text


@dataclass(slots=True)
class ImageRecognition:
    quality: ImageQuality
    plates: list[PlateRecognition]
    detector: ModelInfo
    ocr: ModelInfo
    timings_ms: dict[str, float]

    @property
    def processing_duration_ms(self) -> float:
        return round(sum(self.timings_ms.values()), 2)


class RecognitionPipeline:
    def __init__(
        self,
        detector: PlateDetector,
        ocr: PlateOcr,
        *,
        validator: PlateValidator | None = None,
        policy: ConfidencePolicy | None = None,
        config: PipelineConfig | None = None,
    ) -> None:
        self.detector = detector
        self.ocr = ocr
        self.validator = validator or PlateValidator()
        self.policy = policy or ConfidencePolicy()
        self.config = config or PipelineConfig()

    def run(self, image: np.ndarray) -> ImageRecognition:
        timings: dict[str, float] = {}

        def lap(name: str, started: float) -> float:
            now = time.perf_counter()
            timings[name] = round((now - started) * 1000, 2)
            return now

        t = time.perf_counter()
        quality = assess_quality(image)
        t = lap("quality", t)

        detections = self.detector.detect(image)[: self.config.max_plates]
        t = lap("detection", t)

        crops: list[tuple[int, np.ndarray, float]] = []
        for i, det in enumerate(detections):
            crop = crop_with_padding(image, det.box, self.config.crop_padding)
            if crop is None:
                continue
            angle = 0.0
            if self.config.deskew:
                crop, angle = deskew(crop)
            if self.config.enhance_contrast:
                crop = enhance_contrast(crop)
            crops.append((i, crop, angle))
        t = lap("preprocessing", t)

        ocr_results = self.ocr.recognize([c for _, c, _ in crops]) if crops else []
        t = lap("ocr", t)

        plates: list[PlateRecognition] = []
        for (i, crop, angle), ocr in zip(crops, ocr_results, strict=True):
            det = detections[i]
            validation = self.validator.validate(ocr.text)
            confidence = round(self.policy.combine(det.confidence, ocr.confidence, validation.score), 4)
            plates.append(
                PlateRecognition(
                    index=len(plates),
                    box=det.box,
                    detection_confidence=round(det.confidence, 4),
                    ocr_confidence=round(ocr.confidence, 4) if ocr.confidence is not None else None,
                    validation=validation,
                    confidence=confidence,
                    decision=self.policy.decide(confidence, validation),
                    crop=crop,
                    deskew_angle=round(angle, 2),
                )
            )
        lap("validation", t)

        log.info(
            "Image recognised",
            extra={"plates": len(plates), "detections": len(detections), "timings_ms": timings},
        )
        return ImageRecognition(quality, plates, self.detector.info, self.ocr.info, timings)
