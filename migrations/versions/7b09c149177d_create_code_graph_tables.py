"""create code graph tables

Revision ID: 7b09c149177d
Revises: 7c4e2a9d1f3b
Create Date: 2026-12-24 18:16:05.383280

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7b09c149177d"
down_revision: str | Sequence[str] | None = "7c4e2a9d1f3b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "code_graphs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_job_id", sa.Uuid(), nullable=False),
        sa.Column("format_version", sa.SmallInteger(), nullable=False),
        sa.Column("node_count", sa.Integer(), nullable=False),
        sa.Column("edge_count", sa.Integer(), nullable=False),
        sa.Column("diagnostic_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["analysis_job_id"],
            ["analysis_jobs.id"],
            name="fk_code_graphs_analysis_job_id_analysis_jobs",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("analysis_job_id", name="uq_code_graphs_analysis_job_id"),
        sa.CheckConstraint(
            "format_version > 0", name="ck_code_graphs_format_version_positive"
        ),
        sa.CheckConstraint(
            "node_count >= 0", name="ck_code_graphs_node_count_non_negative"
        ),
        sa.CheckConstraint(
            "edge_count >= 0", name="ck_code_graphs_edge_count_non_negative"
        ),
        sa.CheckConstraint(
            "diagnostic_count >= 0",
            name="ck_code_graphs_diagnostic_count_non_negative",
        ),
    )
    op.create_table(
        "code_graph_nodes",
        sa.Column("graph_id", sa.Uuid(), nullable=False),
        sa.Column("symbol_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("qualified_name", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("start_column", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("end_column", sa.Integer(), nullable=False),
        sa.Column("parent_symbol_id", sa.String(length=32), nullable=True),
        sa.Column("is_async", sa.Boolean(), nullable=False),
        sa.Column(
            "decorators",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("import_source", sa.Text(), nullable=True),
        sa.Column("imported_name", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("graph_id", "symbol_id"),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["code_graphs.id"],
            name="fk_code_graph_nodes_graph_id_code_graphs",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "kind IN ('module', 'class', 'interface', 'function', 'method', 'import')",
            name="symbol_kind",
        ),
        sa.CheckConstraint(
            "language IN ('python', 'javascript', 'typescript', 'java', 'c', "
            "'cpp', 'go', 'rust', 'php', 'ruby', 'html', 'css', 'json', 'yaml', "
            "'sql', 'markdown')",
            name="language",
        ),
        sa.CheckConstraint(
            "symbol_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_nodes_symbol_id_hex",
        ),
        sa.CheckConstraint(
            "parent_symbol_id IS NULL OR parent_symbol_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_nodes_parent_symbol_id_hex",
        ),
        sa.CheckConstraint(
            "start_line >= 0 AND start_column >= 0 AND end_line >= 0 "
            "AND end_column >= 0",
            name="ck_code_graph_nodes_positions_non_negative",
        ),
        sa.CheckConstraint(
            "(end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_nodes_end_not_before_start",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(decorators) = 'array'",
            name="ck_code_graph_nodes_decorators_array",
        ),
    )
    op.create_table(
        "code_graph_edges",
        sa.Column("graph_id", sa.Uuid(), nullable=False),
        sa.Column("relationship_id", sa.String(length=32), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("source_symbol_id", sa.String(length=32), nullable=False),
        sa.Column("target_symbol_id", sa.String(length=32), nullable=True),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("start_column", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("end_column", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("graph_id", "relationship_id"),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["code_graphs.id"],
            name="fk_code_graph_edges_graph_id_code_graphs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["graph_id", "source_symbol_id"],
            ["code_graph_nodes.graph_id", "code_graph_nodes.symbol_id"],
            name="fk_code_graph_edges_source_node",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["graph_id", "target_symbol_id"],
            ["code_graph_nodes.graph_id", "code_graph_nodes.symbol_id"],
            name="fk_code_graph_edges_target_node",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "type IN ('contains', 'imports', 'calls')",
            name="relationship_type",
        ),
        sa.CheckConstraint(
            "status IN ('resolved', 'partially_resolved', 'unresolved')",
            name="resolution_status",
        ),
        sa.CheckConstraint(
            "relationship_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_edges_relationship_id_hex",
        ),
        sa.CheckConstraint(
            "source_symbol_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_edges_source_symbol_id_hex",
        ),
        sa.CheckConstraint(
            "target_symbol_id IS NULL OR target_symbol_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_edges_target_symbol_id_hex",
        ),
        sa.CheckConstraint(
            "start_line >= 0 AND start_column >= 0 AND end_line >= 0 "
            "AND end_column >= 0",
            name="ck_code_graph_edges_positions_non_negative",
        ),
        sa.CheckConstraint(
            "(end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_edges_end_not_before_start",
        ),
        sa.CheckConstraint(
            "(target_symbol_id IS NULL) = (status = 'unresolved')",
            name="ck_code_graph_edges_resolution_matches_target",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_code_graph_edges_metadata_object",
        ),
    )
    op.create_index(
        "ix_code_graph_edges_graph_id_source_symbol_id",
        "code_graph_edges",
        ["graph_id", "source_symbol_id"],
    )
    op.create_index(
        "ix_code_graph_edges_graph_id_target_symbol_id",
        "code_graph_edges",
        ["graph_id", "target_symbol_id"],
    )
    op.create_table(
        "code_graph_diagnostics",
        sa.Column("graph_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("start_line", sa.Integer(), nullable=True),
        sa.Column("start_column", sa.Integer(), nullable=True),
        sa.Column("end_line", sa.Integer(), nullable=True),
        sa.Column("end_column", sa.Integer(), nullable=True),
        sa.Column("subject_id", sa.String(length=32), nullable=True),
        sa.Column("subject_type", sa.String(length=16), nullable=True),
        sa.Column(
            "context",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("graph_id", "ordinal"),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["code_graphs.id"],
            name="fk_code_graph_diagnostics_graph_id_code_graphs",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "stage IN ('symbol_extraction', 'relationship_extraction', "
            "'graph_construction')",
            name="diagnostic_stage",
        ),
        sa.CheckConstraint(
            "language IN ('python', 'javascript', 'typescript', 'java', 'c', "
            "'cpp', 'go', 'rust', 'php', 'ruby', 'html', 'css', 'json', 'yaml', "
            "'sql', 'markdown')",
            name="diagnostic_language",
        ),
        sa.CheckConstraint(
            "subject_type IN ('symbol', 'relationship')",
            name="diagnostic_subject_type",
        ),
        sa.CheckConstraint(
            "ordinal >= 0", name="ck_code_graph_diagnostics_ordinal_non_negative"
        ),
        sa.CheckConstraint(
            "code ~ '^[a-z][a-z0-9_]*$' AND char_length(code) <= 64",
            name="ck_code_graph_diagnostics_code_format",
        ),
        sa.CheckConstraint(
            "subject_id IS NULL OR subject_id ~ '^[0-9a-f]{32}$'",
            name="ck_code_graph_diagnostics_subject_id_hex",
        ),
        sa.CheckConstraint(
            "(subject_id IS NULL) = (subject_type IS NULL)",
            name="ck_code_graph_diagnostics_subject_pair",
        ),
        sa.CheckConstraint(
            "(stage = 'graph_construction') = (subject_id IS NOT NULL)",
            name="ck_code_graph_diagnostics_graph_subject_required",
        ),
        sa.CheckConstraint(
            "(start_line IS NULL) = (start_column IS NULL)",
            name="ck_code_graph_diagnostics_start_pair",
        ),
        sa.CheckConstraint(
            "(end_line IS NULL) = (end_column IS NULL)",
            name="ck_code_graph_diagnostics_end_pair",
        ),
        sa.CheckConstraint(
            "end_line IS NULL OR start_line IS NOT NULL",
            name="ck_code_graph_diagnostics_end_requires_start",
        ),
        sa.CheckConstraint(
            "(start_line IS NULL OR start_line >= 0) AND "
            "(start_column IS NULL OR start_column >= 0) AND "
            "(end_line IS NULL OR end_line >= 0) AND "
            "(end_column IS NULL OR end_column >= 0)",
            name="ck_code_graph_diagnostics_positions_non_negative",
        ),
        sa.CheckConstraint(
            "end_line IS NULL OR (end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_diagnostics_end_not_before_start",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(context) = 'object'",
            name="ck_code_graph_diagnostics_context_object",
        ),
    )


def downgrade() -> None:
    op.drop_table("code_graph_diagnostics")
    op.drop_index(
        "ix_code_graph_edges_graph_id_target_symbol_id",
        table_name="code_graph_edges",
    )
    op.drop_index(
        "ix_code_graph_edges_graph_id_source_symbol_id",
        table_name="code_graph_edges",
    )
    op.drop_table("code_graph_edges")
    op.drop_table("code_graph_nodes")
    op.drop_table("code_graphs")
