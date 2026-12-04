"""Deterministic test doubles implementing the detector/OCR interfaces (tests only)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ai.detection.base import DetectorConfig
from ai.ocr.base import OcrConfig
from ai.types import Detection, ModelInfo, OcrResult


class FakeDetector:
    def __init__(self, detections: Sequence[Detection]) -> None:
        self.detections = list(detections)
        self.config = DetectorConfig()
        self.info = ModelInfo(kind="detector", name="fake-detector", version="1", framework="test")
        self.calls = 0

    def detect(self, image: np.ndarray) -> list[Detection]:
        self.calls += 1
        return list(self.detections)


class FakeOcr:
    def __init__(self, results: Sequence[OcrResult]) -> None:
        self.results = list(results)
        self.config = OcrConfig()
        self.info = ModelInfo(kind="ocr", name="fake-ocr", version="1", framework="test")
        self.batches: list[int] = []

    def recognize(self, crops: Sequence[np.ndarray]) -> list[OcrResult]:
        self.batches.append(len(crops))
        return self.results[: len(crops)]
