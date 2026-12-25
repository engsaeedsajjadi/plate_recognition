"""Detector interface and shared post-processing (box validation, NMS)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import cv2
import numpy as np

from ai.types import BoundingBox, Detection, ModelInfo


@dataclass(frozen=True, slots=True)
class DetectorConfig:
    confidence_threshold: float = 0.5
    iou_threshold: float = 0.4
    input_size: int = 416
    """Square network input in pixels (multiple of 32). The bundled YOLOv3 found all samples at 416."""
    min_box_side: int = 8
    """Boxes narrower or shorter than this (pixels) are discarded."""
    min_aspect: float = 0.7
    max_aspect: float = 10.0
    """Plates are wider than tall: car plates ~4.5:1, motorcycle plates ~1.3:1."""
    max_detections: int = 20

    def __post_init__(self) -> None:
        if not 0 < self.confidence_threshold < 1 or not 0 < self.iou_threshold < 1:
            raise ValueError("thresholds must be in (0, 1)")
        if self.input_size % 32:
            raise ValueError("input_size must be a multiple of 32")


@runtime_checkable
class PlateDetector(Protocol):
    info: ModelInfo
    config: DetectorConfig

    def detect(self, image: np.ndarray) -> list[Detection]:
        """Return plate detections for a BGR image, highest confidence first."""
        ...


def validate_box(
    x1: float, y1: float, x2: float, y2: float, width: int, height: int, config: DetectorConfig
) -> BoundingBox | None:
    """Clip a box to the image and reject degenerate or implausibly shaped boxes."""
    bx1, by1 = max(0, round(float(x1))), max(0, round(float(y1)))
    bx2, by2 = min(width, round(float(x2))), min(height, round(float(y2)))
    box = BoundingBox(bx1, by1, bx2, by2)
    if box.width < config.min_box_side or box.height < config.min_box_side:
        return None
    if not config.min_aspect <= box.width / box.height <= config.max_aspect:
        return None
    return box


def non_max_suppression(
    boxes: Sequence[BoundingBox], scores: Sequence[float], config: DetectorConfig
) -> list[Detection]:
    if not boxes:
        return []
    xywh = [[b.x1, b.y1, b.width, b.height] for b in boxes]
    keep = cv2.dnn.NMSBoxes(xywh, list(scores), config.confidence_threshold, config.iou_threshold)
    indices = np.array(keep).flatten().tolist() if len(keep) else []
    detections = [Detection(boxes[i], float(scores[i])) for i in indices]
    detections.sort(key=lambda d: d.confidence, reverse=True)
    return detections[: config.max_detections]
