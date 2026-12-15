"""Начальная миграция: создание шести таблиц схемы БД.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Создаёт таблицы users, projects, analysis_runs, code_findings, patches, logs."""
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "owner_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_url", sa.String(length=500), nullable=True),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("metrics_before", sa.JSON(), nullable=True),
        sa.Column("metrics_after", sa.JSON(), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_analysis_runs_project_started", "analysis_runs", ["project_id", "started_at"])

    op.create_table(
        "code_findings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=36),
            sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_path", sa.String(length=500), nullable=False),
        sa.Column("symbol_name", sa.String(length=200), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("smell_type", sa.String(length=64), nullable=False),
        sa.Column("feature_vector", sa.JSON(), nullable=False),
        sa.Column("ml_score", sa.Float(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
    )
    op.create_index("ix_code_findings_run_score", "code_findings", ["run_id", "ml_score"])
    op.create_index("ix_code_findings_smell_type", "code_findings", ["smell_type"])

    op.create_table(
        "refactoring_patches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "finding_id",
            sa.String(length=36),
            sa.ForeignKey("code_findings.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("refactoring_type", sa.String(length=64), nullable=False),
        sa.Column("unified_diff", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "verification_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "patch_id",
            sa.String(length=36),
            sa.ForeignKey("refactoring_patches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sandbox_status", sa.String(length=32), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("output_log", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_logs_patch_id", "verification_logs", ["patch_id"])


def downgrade() -> None:
    """Откатывает начальную схему в обратном порядке зависимостей."""
    op.drop_table("verification_logs")
    op.drop_table("refactoring_patches")
    op.drop_table("code_findings")
    op.drop_table("analysis_runs")
    op.drop_table("projects")
    op.drop_table("users")
