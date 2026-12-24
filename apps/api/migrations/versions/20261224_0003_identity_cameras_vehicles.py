"""Organisations, users, sessions, audit log, cameras, vehicles and tenant columns.

Existing recognition rows are kept with NULL organisation (not visible through the API).

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), primary_key=True)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def _branch_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["branch_id", "organization_id"], ["branches.id", "branches.organization_id"]
    )


def upgrade() -> None:
    op.create_table(
        "organizations",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_stamps(),
    )
    op.create_table(
        "branches",
        _id(),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("address", sa.String(500)),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("organization_id", "name"),
        sa.UniqueConstraint("id", "organization_id"),
    )
    op.create_table(
        "users",
        _id(),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_superadmin", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        *_stamps(),
    )
    op.create_table(
        "memberships",
        _id(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("branch_id", sa.Uuid()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("user_id", "organization_id"),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'branch_manager', 'operator', 'security_officer', 'viewer')",
            name="role",
        ),
        sa.CheckConstraint("role <> 'branch_manager' OR branch_id IS NOT NULL", name="manager_has_branch"),
        _branch_fk(),
    )
    op.create_index("ix_memberships_organization_id", "memberships", ["organization_id"])
    op.create_table(
        "refresh_sessions",
        _id(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_refresh_sessions_family_id", "refresh_sessions", ["family_id"])
    op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"])
    op.create_table(
        "audit_logs",
        _id(),
        sa.Column("organization_id", sa.Uuid()),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(32)),
        sa.Column("target_id", sa.Uuid()),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("ip_address", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_logs_org_created", "audit_logs", ["organization_id", "created_at"])
    op.execute(
        """
        CREATE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_logs is append-only'; END $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only()"
    )
    op.create_table(
        "cameras",
        _id(),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("location", sa.String(500)),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("stream_url_encrypted", sa.Text()),
        sa.Column("stream_address", sa.String(300)),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("branch_id", "name"),
        sa.CheckConstraint("direction IN ('in', 'out', 'both')", name="direction"),
        _branch_fk(),
    )
    op.create_index("ix_cameras_organization_id", "cameras", ["organization_id"])
    op.create_table(
        "vehicles",
        _id(),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("category", sa.String(64)),
        sa.Column("make", sa.String(64)),
        sa.Column("model", sa.String(64)),
        sa.Column("color", sa.String(32)),
        sa.Column("owner_name", sa.String(200)),
        sa.Column("notes", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("id", "organization_id"),
        sa.CheckConstraint("status IN ('active', 'inactive', 'blocked')", name="status"),
    )
    op.create_index("ix_vehicles_organization_id", "vehicles", ["organization_id"])
    op.create_table(
        "vehicle_plates",
        _id(),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("plate", sa.String(64), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("organization_id", "plate"),
        sa.ForeignKeyConstraint(
            ["vehicle_id", "organization_id"],
            ["vehicles.id", "vehicles.organization_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_vehicle_plates_vehicle_id", "vehicle_plates", ["vehicle_id"])

    for table in ("recognition_runs", "recognition_results"):
        op.add_column(table, sa.Column("organization_id", sa.Uuid()))
        op.add_column(table, sa.Column("branch_id", sa.Uuid()))
        op.create_foreign_key(
            f"fk_{table}_organization_id_organizations",
            table,
            "organizations",
            ["organization_id"],
            ["id"],
        )
        op.create_foreign_key(
            f"fk_{table}_branch_id_branches",
            table,
            "branches",
            ["branch_id", "organization_id"],
            ["id", "organization_id"],
        )
    op.add_column("recognition_runs", sa.Column("camera_id", sa.Uuid()))
    op.add_column("recognition_runs", sa.Column("submitted_by", sa.Uuid()))
    op.create_foreign_key(
        "fk_recognition_runs_camera_id_cameras", "recognition_runs", "cameras", ["camera_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_recognition_runs_submitted_by_users", "recognition_runs", "users", ["submitted_by"], ["id"]
    )
    op.create_index("ix_recognition_runs_org_created", "recognition_runs", ["organization_id", "created_at"])
    op.create_index(
        "ix_recognition_results_org_plate", "recognition_results", ["organization_id", "final_text"]
    )
    op.add_column("recognition_reviews", sa.Column("reviewer_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_recognition_reviews_reviewer_id_users",
        "recognition_reviews",
        "users",
        ["reviewer_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_column("recognition_reviews", "reviewer_id")
    op.drop_index("ix_recognition_results_org_plate", "recognition_results")
    op.drop_index("ix_recognition_runs_org_created", "recognition_runs")
    for column in ("submitted_by", "camera_id", "branch_id", "organization_id"):
        op.drop_column("recognition_runs", column)
    for column in ("branch_id", "organization_id"):
        op.drop_column("recognition_results", column)
    for table in (
        "vehicle_plates",
        "vehicles",
        "cameras",
        "audit_logs",
        "refresh_sessions",
        "memberships",
        "users",
        "branches",
        "organizations",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION audit_logs_append_only()")
