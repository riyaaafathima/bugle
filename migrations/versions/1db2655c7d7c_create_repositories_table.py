"""create repositories table

Revision ID: 1db2655c7d7c
Revises:
Create Date: 2026-12-22 17:15:25.963643

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1db2655c7d7c"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repositories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("remote_url", sa.String(length=2048), nullable=False),
        sa.Column("default_branch", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('pending', 'cloning', 'ready', 'failed')",
            name="repository_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("repositories")
