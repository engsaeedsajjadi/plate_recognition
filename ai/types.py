"""Framework-independent value types shared by all engine components."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Axis-aligned box in pixel coordinates of the original image (x2/y2 exclusive)."""

    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    def as_list(self) -> list[int]:
        return [self.x1, self.y1, self.x2, self.y2]


@dataclass(frozen=True, slots=True)
class Detection:
    box: BoundingBox
    confidence: float
    label: str = "license_plate"


@dataclass(frozen=True, slots=True)
class OcrResult:
    text: str
    confidence: float | None
    """Plate-level confidence in [0, 1], or None when the provider does not report one."""
    char_confidences: tuple[float, ...] | None = None


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Identifies exactly which model produced a result (persisted with every recognition)."""

    kind: Literal["detector", "ocr"]
    name: str
    version: str
    framework: str
    sha256: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.name}:{self.version}"
