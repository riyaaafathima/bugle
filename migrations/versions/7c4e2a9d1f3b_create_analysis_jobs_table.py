"""create analysis_jobs table

Revision ID: 7c4e2a9d1f3b
Revises: 1db2655c7d7c
Create Date: 2026-12-23 21:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c4e2a9d1f3b"
down_revision: str | Sequence[str] | None = "1db2655c7d7c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=True),
        sa.Column("attempt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_analysis_jobs_repository_id_repositories",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="analysis_job_status",
        ),
        sa.CheckConstraint(
            "stage IN ('cloning', 'discovering_files', 'parsing', "
            "'building_graph', 'investigating')",
            name="analysis_stage",
        ),
        sa.CheckConstraint(
            "attempt >= 0", name="ck_analysis_jobs_attempt_non_negative"
        ),
        sa.CheckConstraint(
            "(status IN ('succeeded', 'failed')) = (finished_at IS NOT NULL)",
            name="ck_analysis_jobs_finished_at_matches_status",
        ),
        sa.CheckConstraint(
            "status <> 'running' OR (started_at IS NOT NULL AND stage IS NOT NULL)",
            name="ck_analysis_jobs_running_has_started",
        ),
    )
    op.create_index(
        "ix_analysis_jobs_repository_id_created_at",
        "analysis_jobs",
        ["repository_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "uq_analysis_jobs_active_repository",
        "analysis_jobs",
        ["repository_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("uq_analysis_jobs_active_repository", table_name="analysis_jobs")
    op.drop_index(
        "ix_analysis_jobs_repository_id_created_at", table_name="analysis_jobs"
    )
    op.drop_table("analysis_jobs")
