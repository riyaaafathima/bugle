from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# Registers the "analysis_jobs" table that the foreign key below references.
import bugle.modules.analysis.infrastructure.models  # noqa: F401
from bugle.infrastructure.database import Base
from bugle.modules.code_intelligence.application.stage_diagnostics import (
    DiagnosticStage,
)
from bugle.modules.code_intelligence.domain import (
    Language,
    RelationshipType,
    ResolutionStatus,
    SymbolKind,
)

SYMBOL_ID_LENGTH = 32
DIAGNOSTIC_CODE_MAX_LENGTH = 64
_HEX_ID = r"^[0-9a-f]{32}$"


class DiagnosticSubjectType(StrEnum):
    SYMBOL = "symbol"
    RELATIONSHIP = "relationship"


def _values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


def _enum(enum: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=_values,
    )


class CodeGraphModel(Base):
    __tablename__ = "code_graphs"
    __table_args__ = (
        UniqueConstraint("analysis_job_id", name="uq_code_graphs_analysis_job_id"),
        CheckConstraint(
            "format_version > 0", name="ck_code_graphs_format_version_positive"
        ),
        CheckConstraint(
            "node_count >= 0", name="ck_code_graphs_node_count_non_negative"
        ),
        CheckConstraint(
            "edge_count >= 0", name="ck_code_graphs_edge_count_non_negative"
        ),
        CheckConstraint(
            "diagnostic_count >= 0",
            name="ck_code_graphs_diagnostic_count_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    analysis_job_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "analysis_jobs.id",
            ondelete="CASCADE",
            name="fk_code_graphs_analysis_job_id_analysis_jobs",
        )
    )
    format_version: Mapped[int] = mapped_column(SmallInteger)
    node_count: Mapped[int] = mapped_column(Integer)
    edge_count: Mapped[int] = mapped_column(Integer)
    diagnostic_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CodeGraphNodeModel(Base):
    __tablename__ = "code_graph_nodes"
    __table_args__ = (
        CheckConstraint(
            f"symbol_id ~ '{_HEX_ID}'",
            name="ck_code_graph_nodes_symbol_id_hex",
        ),
        CheckConstraint(
            f"parent_symbol_id IS NULL OR parent_symbol_id ~ '{_HEX_ID}'",
            name="ck_code_graph_nodes_parent_symbol_id_hex",
        ),
        CheckConstraint(
            "start_line >= 0 AND start_column >= 0 AND end_line >= 0 "
            "AND end_column >= 0",
            name="ck_code_graph_nodes_positions_non_negative",
        ),
        CheckConstraint(
            "(end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_nodes_end_not_before_start",
        ),
        CheckConstraint(
            "jsonb_typeof(decorators) = 'array'",
            name="ck_code_graph_nodes_decorators_array",
        ),
    )

    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "code_graphs.id",
            ondelete="CASCADE",
            name="fk_code_graph_nodes_graph_id_code_graphs",
        ),
        primary_key=True,
    )
    symbol_id: Mapped[str] = mapped_column(String(SYMBOL_ID_LENGTH), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[SymbolKind] = mapped_column(_enum(SymbolKind, "symbol_kind", 16))
    language: Mapped[Language] = mapped_column(_enum(Language, "language", 16))
    path: Mapped[str] = mapped_column(Text)
    qualified_name: Mapped[str] = mapped_column(Text)
    start_line: Mapped[int] = mapped_column(Integer)
    start_column: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    end_column: Mapped[int] = mapped_column(Integer)
    parent_symbol_id: Mapped[str | None] = mapped_column(String(SYMBOL_ID_LENGTH))
    is_async: Mapped[bool] = mapped_column(Boolean)
    decorators: Mapped[list[str]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    import_source: Mapped[str | None] = mapped_column(Text)
    imported_name: Mapped[str | None] = mapped_column(Text)


class CodeGraphEdgeModel(Base):
    __tablename__ = "code_graph_edges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["graph_id", "source_symbol_id"],
            ["code_graph_nodes.graph_id", "code_graph_nodes.symbol_id"],
            name="fk_code_graph_edges_source_node",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["graph_id", "target_symbol_id"],
            ["code_graph_nodes.graph_id", "code_graph_nodes.symbol_id"],
            name="fk_code_graph_edges_target_node",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            f"relationship_id ~ '{_HEX_ID}'",
            name="ck_code_graph_edges_relationship_id_hex",
        ),
        CheckConstraint(
            f"source_symbol_id ~ '{_HEX_ID}'",
            name="ck_code_graph_edges_source_symbol_id_hex",
        ),
        CheckConstraint(
            f"target_symbol_id IS NULL OR target_symbol_id ~ '{_HEX_ID}'",
            name="ck_code_graph_edges_target_symbol_id_hex",
        ),
        CheckConstraint(
            "start_line >= 0 AND start_column >= 0 AND end_line >= 0 "
            "AND end_column >= 0",
            name="ck_code_graph_edges_positions_non_negative",
        ),
        CheckConstraint(
            "(end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_edges_end_not_before_start",
        ),
        CheckConstraint(
            "(target_symbol_id IS NULL) = (status = 'unresolved')",
            name="ck_code_graph_edges_resolution_matches_target",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_code_graph_edges_metadata_object",
        ),
    )

    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "code_graphs.id",
            ondelete="CASCADE",
            name="fk_code_graph_edges_graph_id_code_graphs",
        ),
        primary_key=True,
    )
    relationship_id: Mapped[str] = mapped_column(
        String(SYMBOL_ID_LENGTH), primary_key=True
    )
    type: Mapped[RelationshipType] = mapped_column(
        _enum(RelationshipType, "relationship_type", 16)
    )
    source_symbol_id: Mapped[str] = mapped_column(String(SYMBOL_ID_LENGTH))
    target_symbol_id: Mapped[str | None] = mapped_column(String(SYMBOL_ID_LENGTH))
    path: Mapped[str] = mapped_column(Text)
    start_line: Mapped[int] = mapped_column(Integer)
    start_column: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    end_column: Mapped[int] = mapped_column(Integer)
    status: Mapped[ResolutionStatus] = mapped_column(
        _enum(ResolutionStatus, "resolution_status", 32)
    )
    relationship_metadata: Mapped[dict[str, str]] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )


Index(
    "ix_code_graph_edges_graph_id_source_symbol_id",
    CodeGraphEdgeModel.graph_id,
    CodeGraphEdgeModel.source_symbol_id,
)
Index(
    "ix_code_graph_edges_graph_id_target_symbol_id",
    CodeGraphEdgeModel.graph_id,
    CodeGraphEdgeModel.target_symbol_id,
)


class CodeGraphDiagnosticModel(Base):
    __tablename__ = "code_graph_diagnostics"
    __table_args__ = (
        CheckConstraint(
            "ordinal >= 0", name="ck_code_graph_diagnostics_ordinal_non_negative"
        ),
        CheckConstraint(
            "code ~ '^[a-z][a-z0-9_]*$' AND char_length(code) <= 64",
            name="ck_code_graph_diagnostics_code_format",
        ),
        CheckConstraint(
            f"subject_id IS NULL OR subject_id ~ '{_HEX_ID}'",
            name="ck_code_graph_diagnostics_subject_id_hex",
        ),
        CheckConstraint(
            "(subject_id IS NULL) = (subject_type IS NULL)",
            name="ck_code_graph_diagnostics_subject_pair",
        ),
        CheckConstraint(
            "(stage = 'graph_construction') = (subject_id IS NOT NULL)",
            name="ck_code_graph_diagnostics_graph_subject_required",
        ),
        CheckConstraint(
            "(start_line IS NULL) = (start_column IS NULL)",
            name="ck_code_graph_diagnostics_start_pair",
        ),
        CheckConstraint(
            "(end_line IS NULL) = (end_column IS NULL)",
            name="ck_code_graph_diagnostics_end_pair",
        ),
        CheckConstraint(
            "end_line IS NULL OR start_line IS NOT NULL",
            name="ck_code_graph_diagnostics_end_requires_start",
        ),
        CheckConstraint(
            "(start_line IS NULL OR start_line >= 0) AND "
            "(start_column IS NULL OR start_column >= 0) AND "
            "(end_line IS NULL OR end_line >= 0) AND "
            "(end_column IS NULL OR end_column >= 0)",
            name="ck_code_graph_diagnostics_positions_non_negative",
        ),
        CheckConstraint(
            "end_line IS NULL OR (end_line, end_column) >= (start_line, start_column)",
            name="ck_code_graph_diagnostics_end_not_before_start",
        ),
        CheckConstraint(
            "jsonb_typeof(context) = 'object'",
            name="ck_code_graph_diagnostics_context_object",
        ),
    )

    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "code_graphs.id",
            ondelete="CASCADE",
            name="fk_code_graph_diagnostics_graph_id_code_graphs",
        ),
        primary_key=True,
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    stage: Mapped[DiagnosticStage] = mapped_column(
        _enum(DiagnosticStage, "diagnostic_stage", 32)
    )
    code: Mapped[str] = mapped_column(String(DIAGNOSTIC_CODE_MAX_LENGTH))
    path: Mapped[str] = mapped_column(Text)
    language: Mapped[Language | None] = mapped_column(
        _enum(Language, "diagnostic_language", 16)
    )
    message: Mapped[str | None] = mapped_column(Text)
    start_line: Mapped[int | None] = mapped_column(Integer)
    start_column: Mapped[int | None] = mapped_column(Integer)
    end_line: Mapped[int | None] = mapped_column(Integer)
    end_column: Mapped[int | None] = mapped_column(Integer)
    subject_id: Mapped[str | None] = mapped_column(String(SYMBOL_ID_LENGTH))
    subject_type: Mapped[DiagnosticSubjectType | None] = mapped_column(
        _enum(DiagnosticSubjectType, "diagnostic_subject_type", 16)
    )
    context: Mapped[dict[str, object]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
