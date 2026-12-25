"""add analysis_jobs.last_dispatched_at

Revision ID: c4e8a1b7d2f0
Revises: 7b09c149177d
Create Date: 2026-12-25 17:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e8a1b7d2f0"
down_revision: str | Sequence[str] | None = "7b09c149177d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "analysis_jobs",
        sa.Column("last_dispatched_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_jobs", "last_dispatched_at")
