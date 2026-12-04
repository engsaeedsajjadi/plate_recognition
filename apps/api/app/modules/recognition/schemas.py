"""API schemas for recognition."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    version: str
    framework: str
    sha256: str | None


class ValidationOut(BaseModel):
    status: str
    format: str | None
    category: str | None
    parts: dict[str, str]
    issues: list[str]


class BoxOut(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int


class ResultOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    plate_index: int
    box: BoxOut
    crop_url: str
    detection_confidence: float
    ocr_confidence: float | None
    validation_score: float
    confidence: float = Field(description="detection × OCR × validation score")
    raw_text: str = Field(description="OCR output exactly as returned by the model")
    normalized_text: str
    display_text: str
    validation: ValidationOut
    decision: Literal["auto_accept", "review", "reject"]
    review_status: Literal["none", "pending", "confirmed", "corrected", "rejected"]
    corrected_text: str | None
    final_text: str = Field(description="corrected_text when corrected by a reviewer, else normalized_text")
    created_at: datetime


class ImageOut(BaseModel):
    width: int
    height: int
    content_type: str
    sha256: str
    url: str


class RunError(BaseModel):
    code: str
    message: str | None


class RunOut(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "processing", "completed", "failed"]
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    image: ImageOut
    quality: dict[str, Any] | None
    timings_ms: dict[str, float] | None
    processing_duration_ms: float | None
    error: RunError | None
    detector: ModelVersionOut | None
    ocr: ModelVersionOut | None
    results: list[ResultOut]


class ReviewIn(BaseModel):
    action: Literal["confirm", "correct", "reject"]
    corrected_text: str | None = Field(default=None, max_length=32)
    reason: str | None = Field(default=None, max_length=1000)
    reviewer: str = Field(
        min_length=1,
        max_length=255,
        description="Reviewer identity (replaced by the authenticated user in Phase 3)",
    )

    @model_validator(mode="after")
    def _corrected_text_rules(self) -> ReviewIn:
        if self.action == "correct" and not (self.corrected_text and self.corrected_text.strip()):
            raise ValueError("corrected_text is required for action 'correct'")
        if self.action != "correct" and self.corrected_text is not None:
            raise ValueError("corrected_text is only allowed for action 'correct'")
        return self


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action: str
    previous_status: str
    new_status: str
    previous_text: str
    corrected_text: str | None
    reason: str | None
    reviewer: str
    created_at: datetime


class ResultDetailOut(ResultOut):
    reviews: list[ReviewOut]


class EngineStatusOut(BaseModel):
    execution: Literal["worker", "inline"]
    reachable: bool
    loaded: bool
    error: str | None
    detector: dict[str, Any] | None
    ocr: dict[str, Any] | None
