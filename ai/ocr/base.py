"""OCR provider interface and shared crop preparation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

import cv2
import numpy as np

from ai.preprocessing import letterbox
from ai.types import ModelInfo, OcrResult

ResizeMode = Literal["letterbox", "stretch", "none"]


@dataclass(frozen=True, slots=True)
class OcrConfig:
    input_size: tuple[int, int] = (256, 64)
    """(width, height) the recogniser expects."""
    resize_mode: ResizeMode = "letterbox"
    """letterbox: keep aspect ratio and pad (default); stretch: plain resize (legacy behaviour);
    none: hand the crop to the provider unchanged."""
    batch_size: int = 16


def prepare_crop(crop_bgr: np.ndarray, config: OcrConfig) -> np.ndarray:
    """BGR crop -> RGB array sized for the recogniser according to ``resize_mode``."""
    if config.resize_mode == "letterbox":
        crop_bgr, _, _ = letterbox(crop_bgr, config.input_size)
    elif config.resize_mode == "stretch":
        crop_bgr = cv2.resize(crop_bgr, config.input_size, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)


@runtime_checkable
class PlateOcr(Protocol):
    info: ModelInfo
    config: OcrConfig

    def recognize(self, crops: Sequence[np.ndarray]) -> list[OcrResult]:
        """Read text from BGR plate crops; returns one result per crop, in order."""
        ...
