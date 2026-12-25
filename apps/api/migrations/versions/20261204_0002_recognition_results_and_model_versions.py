"""recognition results and model versions

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04 08:55:37.918460+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_versions",
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=128), nullable=False),
        sa.Column("framework", sa.String(length=128), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("kind IN ('detector', 'ocr')", name=op.f("ck_model_versions_kind")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_versions")),
        sa.UniqueConstraint("kind", "name", "version", name=op.f("uq_model_versions_kind_name_version")),
    )
    op.create_table(
        "recognition_runs",
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("image_sha256", sa.String(length=64), nullable=False),
        sa.Column("image_key", sa.String(length=512), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("quality", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("timings_ms", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("processing_duration_ms", sa.Float(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("detector_version_id", sa.Uuid(), nullable=True),
        sa.Column("ocr_version_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed')",
            name=op.f("ck_recognition_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["detector_version_id"],
            ["model_versions.id"],
            name=op.f("fk_recognition_runs_detector_version_id_model_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["ocr_version_id"],
            ["model_versions.id"],
            name=op.f("fk_recognition_runs_ocr_version_id_model_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recognition_runs")),
    )
    op.create_index("ix_recognition_runs_created_at", "recognition_runs", ["created_at"], unique=False)
    op.create_index("ix_recognition_runs_status", "recognition_runs", ["status"], unique=False)
    op.create_table(
        "recognition_results",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("plate_index", sa.Integer(), nullable=False),
        sa.Column("box_x1", sa.Integer(), nullable=False),
        sa.Column("box_y1", sa.Integer(), nullable=False),
        sa.Column("box_x2", sa.Integer(), nullable=False),
        sa.Column("box_y2", sa.Integer(), nullable=False),
        sa.Column("crop_key", sa.String(length=512), nullable=False),
        sa.Column("deskew_angle", sa.Float(), nullable=False),
        sa.Column("detection_confidence", sa.Float(), nullable=False),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.Column("validation_score", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("raw_text", sa.String(length=64), nullable=False),
        sa.Column("normalized_text", sa.String(length=64), nullable=False),
        sa.Column("display_text", sa.String(length=64), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("plate_format", sa.String(length=64), nullable=True),
        sa.Column("plate_category", sa.String(length=64), nullable=True),
        sa.Column("plate_parts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("validation_issues", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("review_status", sa.String(length=16), nullable=False),
        sa.Column("corrected_text", sa.String(length=64), nullable=True),
        sa.Column("final_text", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "decision IN ('auto_accept', 'review', 'reject')", name=op.f("ck_recognition_results_decision")
        ),
        sa.CheckConstraint(
            "review_status IN ('none', 'pending', 'confirmed', 'corrected', 'rejected')",
            name=op.f("ck_recognition_results_review_status"),
        ),
        sa.CheckConstraint(
            "detection_confidence BETWEEN 0 AND 1", name=op.f("ck_recognition_results_detection_confidence")
        ),
        sa.CheckConstraint(
            "ocr_confidence IS NULL OR ocr_confidence BETWEEN 0 AND 1",
            name=op.f("ck_recognition_results_ocr_confidence"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["recognition_runs.id"],
            name=op.f("fk_recognition_results_run_id_recognition_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recognition_results")),
        sa.UniqueConstraint("run_id", "plate_index", name=op.f("uq_recognition_results_run_id_plate_index")),
    )
    op.create_index("ix_recognition_results_created_at", "recognition_results", ["created_at"], unique=False)
    op.create_index("ix_recognition_results_final_text", "recognition_results", ["final_text"], unique=False)
    op.create_index(
        "ix_recognition_results_normalized_text", "recognition_results", ["normalized_text"], unique=False
    )
    op.create_index(
        "ix_recognition_results_review_status", "recognition_results", ["review_status"], unique=False
    )
    op.create_table(
        "recognition_reviews",
        sa.Column("result_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("previous_status", sa.String(length=16), nullable=False),
        sa.Column("new_status", sa.String(length=16), nullable=False),
        sa.Column("previous_text", sa.String(length=64), nullable=False),
        sa.Column("corrected_text", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reviewer", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "action IN ('confirm', 'correct', 'reject')", name=op.f("ck_recognition_reviews_action")
        ),
        sa.ForeignKeyConstraint(
            ["result_id"],
            ["recognition_results.id"],
            name=op.f("fk_recognition_reviews_result_id_recognition_results"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recognition_reviews")),
    )
    op.create_index("ix_recognition_reviews_result_id", "recognition_reviews", ["result_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_recognition_reviews_result_id", table_name="recognition_reviews")
    op.drop_table("recognition_reviews")
    op.drop_index("ix_recognition_results_review_status", table_name="recognition_results")
    op.drop_index("ix_recognition_results_normalized_text", table_name="recognition_results")
    op.drop_index("ix_recognition_results_final_text", table_name="recognition_results")
    op.drop_index("ix_recognition_results_created_at", table_name="recognition_results")
    op.drop_table("recognition_results")
    op.drop_index("ix_recognition_runs_status", table_name="recognition_runs")
    op.drop_index("ix_recognition_runs_created_at", table_name="recognition_runs")
    op.drop_table("recognition_runs")
    op.drop_table("model_versions")
