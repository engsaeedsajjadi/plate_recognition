"""Recognition persistence: model versions, runs (one per submitted image), per-plate results, reviews.

Original recognition output (raw/normalised text, confidences) is immutable; corrections live in
``corrected_text``/``final_text`` and every review action is appended to ``recognition_reviews``.
Runs and results carry the organisation (and optional branch); rows from before authentication
existed have neither and are not visible through the API.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RUN_STATUSES = ("queued", "processing", "completed", "failed")
DECISIONS = ("auto_accept", "review", "reject")
REVIEW_STATUSES = ("none", "pending", "confirmed", "corrected", "rejected")
REVIEW_ACTIONS = ("confirm", "correct", "reject")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class ModelVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("kind", "name", "version"),
        CheckConstraint(_in("kind", ("detector", "ocr")), name="kind"),
    )

    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(255))
    version: Mapped[str] = mapped_column(String(128))
    framework: Mapped[str] = mapped_column(String(128))
    sha256: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecognitionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recognition_runs"
    __table_args__ = (
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        Index("ix_recognition_runs_created_at", "created_at"),
        Index("ix_recognition_runs_status", "status"),
        Index("ix_recognition_runs_org_created", "organization_id", "created_at"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"]),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID | None]
    camera_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cameras.id"))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    source: Mapped[str] = mapped_column(String(32), default="upload")
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(64))
    image_sha256: Mapped[str] = mapped_column(String(64))
    image_key: Mapped[str] = mapped_column(String(512))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    quality: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    timings_ms: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    processing_duration_ms: Mapped[float | None] = mapped_column(Float)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    detector_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id"))
    ocr_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    results: Mapped[list[RecognitionResult]] = relationship(
        back_populates="run", order_by="RecognitionResult.plate_index", cascade="all, delete-orphan"
    )
    detector_version: Mapped[ModelVersion | None] = relationship(foreign_keys=[detector_version_id])
    ocr_version: Mapped[ModelVersion | None] = relationship(foreign_keys=[ocr_version_id])


class RecognitionResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "recognition_results"
    __table_args__ = (
        UniqueConstraint("run_id", "plate_index"),
        CheckConstraint(_in("decision", DECISIONS), name="decision"),
        CheckConstraint(_in("review_status", REVIEW_STATUSES), name="review_status"),
        CheckConstraint("detection_confidence BETWEEN 0 AND 1", name="detection_confidence"),
        CheckConstraint("ocr_confidence IS NULL OR ocr_confidence BETWEEN 0 AND 1", name="ocr_confidence"),
        Index("ix_recognition_results_final_text", "final_text"),
        Index("ix_recognition_results_normalized_text", "normalized_text"),
        Index("ix_recognition_results_review_status", "review_status"),
        Index("ix_recognition_results_created_at", "created_at"),
        Index("ix_recognition_results_org_plate", "organization_id", "final_text"),
        ForeignKeyConstraint(["branch_id", "organization_id"], ["branches.id", "branches.organization_id"]),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recognition_runs.id", ondelete="CASCADE"))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID | None]
    plate_index: Mapped[int] = mapped_column(Integer)
    box_x1: Mapped[int] = mapped_column(Integer)
    box_y1: Mapped[int] = mapped_column(Integer)
    box_x2: Mapped[int] = mapped_column(Integer)
    box_y2: Mapped[int] = mapped_column(Integer)
    crop_key: Mapped[str] = mapped_column(String(512))
    deskew_angle: Mapped[float] = mapped_column(Float, default=0.0)

    detection_confidence: Mapped[float] = mapped_column(Float)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    validation_score: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)

    raw_text: Mapped[str] = mapped_column(String(64))
    normalized_text: Mapped[str] = mapped_column(String(64))
    display_text: Mapped[str] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(String(32))
    plate_format: Mapped[str | None] = mapped_column(String(64))
    plate_category: Mapped[str | None] = mapped_column(String(64))
    plate_parts: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    validation_issues: Mapped[list[str]] = mapped_column(JSONB, default=list)

    decision: Mapped[str] = mapped_column(String(16))
    review_status: Mapped[str] = mapped_column(String(16), default="none")
    corrected_text: Mapped[str | None] = mapped_column(String(64))
    final_text: Mapped[str] = mapped_column(String(64))
    """corrected_text when a reviewer corrected the plate, otherwise normalized_text."""

    run: Mapped[RecognitionRun] = relationship(back_populates="results")
    reviews: Mapped[list[RecognitionReview]] = relationship(
        back_populates="result", order_by="RecognitionReview.created_at", cascade="all, delete-orphan"
    )


class RecognitionReview(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "recognition_reviews"
    __table_args__ = (
        CheckConstraint(_in("action", REVIEW_ACTIONS), name="action"),
        Index("ix_recognition_reviews_result_id", "result_id"),
    )

    result_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recognition_results.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(16))
    previous_status: Mapped[str] = mapped_column(String(16))
    new_status: Mapped[str] = mapped_column(String(16))
    previous_text: Mapped[str] = mapped_column(String(64))
    corrected_text: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(255))
    """The reviewer's email at the time of the review."""
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    result: Mapped[RecognitionResult] = relationship(back_populates="reviews")
