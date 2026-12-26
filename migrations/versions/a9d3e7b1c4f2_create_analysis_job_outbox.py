"""create analysis_job_outbox table

Revision ID: a9d3e7b1c4f2
Revises: c4e8a1b7d2f0
Create Date: 2026-12-26 16:28:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9d3e7b1c4f2"
down_revision: str | Sequence[str] | None = "c4e8a1b7d2f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_job_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_job_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "attempts", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_analysis_job_outbox_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "analysis_job_id", name="uq_analysis_job_outbox_analysis_job_id"
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_analysis_job_outbox_attempts_non_negative",
        ),
    )
    op.create_index(
        "ix_analysis_job_outbox_unpublished",
        "analysis_job_outbox",
        ["next_attempt_at", "created_at", "id"],
        unique=False,
        postgresql_where=sa.text("published_at IS NULL"),
    )
    # Existing queued jobs predate the outbox. Give each one a pending dispatch
    # intent so a later publisher can send it. Running and terminal jobs are
    # left without a row.
    op.execute(
        sa.text(
            """
            INSERT INTO analysis_job_outbox (
                id,
                analysis_job_id,
                created_at,
                published_at,
                attempts,
                next_attempt_at,
                last_error
            )
            SELECT
                gen_random_uuid(),
                analysis_jobs.id,
                analysis_jobs.created_at,
                NULL,
                0,
                NULL,
                NULL
            FROM analysis_jobs
            WHERE analysis_jobs.status = 'queued'
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_analysis_job_outbox_unpublished", table_name="analysis_job_outbox"
    )
    op.drop_table("analysis_job_outbox")
