from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKeyConstraint,
    Integer,
    SmallInteger,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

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
from bugle.modules.code_intelligence.infrastructure import (
    CodeGraphDiagnosticModel,
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
    DiagnosticSubjectType,
)

GRAPH = CodeGraphModel.__table__
NODES = CodeGraphNodeModel.__table__
EDGES = CodeGraphEdgeModel.__table__
DIAGNOSTICS = CodeGraphDiagnosticModel.__table__


def _checks(table) -> set[str | None]:
    return {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }


def _foreign_keys(table) -> dict[str | None, ForeignKeyConstraint]:
    return {
        constraint.name: constraint
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    }


def test_models_use_shared_base_metadata() -> None:
    assert issubclass(CodeGraphModel, Base)
    assert issubclass(CodeGraphModel, DeclarativeBase)
    assert Base.metadata.tables["code_graphs"] is GRAPH
    assert Base.metadata.tables["code_graph_nodes"] is NODES
    assert Base.metadata.tables["code_graph_edges"] is EDGES
    assert Base.metadata.tables["code_graph_diagnostics"] is DIAGNOSTICS


def test_code_graphs_header_columns_and_keys() -> None:
    assert set(GRAPH.columns.keys()) == {
        "id",
        "analysis_job_id",
        "format_version",
        "node_count",
        "edge_count",
        "diagnostic_count",
        "created_at",
    }
    assert [column.name for column in GRAPH.primary_key.columns] == ["id"]
    assert isinstance(GRAPH.c.id.type, Uuid)
    assert isinstance(GRAPH.c.format_version.type, SmallInteger)
    assert isinstance(GRAPH.c.node_count.type, Integer)
    assert GRAPH.c.created_at.type.timezone is True
    unique = {
        constraint.name: constraint
        for constraint in GRAPH.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert list(unique["uq_code_graphs_analysis_job_id"].columns.keys()) == [
        "analysis_job_id"
    ]
    (job_fk,) = GRAPH.c.analysis_job_id.foreign_keys
    assert job_fk.target_fullname == "analysis_jobs.id"
    assert job_fk.ondelete == "CASCADE"
    assert job_fk.constraint.name == "fk_code_graphs_analysis_job_id_analysis_jobs"
    assert {
        "ck_code_graphs_format_version_positive",
        "ck_code_graphs_node_count_non_negative",
        "ck_code_graphs_edge_count_non_negative",
        "ck_code_graphs_diagnostic_count_non_negative",
    } <= _checks(GRAPH)


def test_code_graph_nodes_reconstruct_every_symbol_field() -> None:
    assert set(NODES.columns.keys()) == {
        "graph_id",
        "symbol_id",
        "name",
        "kind",
        "language",
        "path",
        "qualified_name",
        "start_line",
        "start_column",
        "end_line",
        "end_column",
        "parent_symbol_id",
        "is_async",
        "decorators",
        "import_source",
        "imported_name",
    }
    assert [column.name for column in NODES.primary_key.columns] == [
        "graph_id",
        "symbol_id",
    ]
    assert NODES.c.parent_symbol_id.nullable is True
    assert NODES.c.parent_symbol_id.foreign_keys == set()
    assert NODES.c.import_source.nullable is True
    assert NODES.c.imported_name.nullable is True
    assert isinstance(NODES.c.decorators.type, JSONB)
    (graph_fk,) = NODES.c.graph_id.foreign_keys
    assert graph_fk.target_fullname == "code_graphs.id"
    assert graph_fk.ondelete == "CASCADE"


def test_code_graph_edges_use_composite_keys_and_nullable_target() -> None:
    assert [column.name for column in EDGES.primary_key.columns] == [
        "graph_id",
        "relationship_id",
    ]
    assert EDGES.c.target_symbol_id.nullable is True
    assert isinstance(EDGES.c["metadata"].type, JSONB)
    assert EDGES.c["metadata"].name == "metadata"
    assert "relationship_metadata" in CodeGraphEdgeModel.__mapper__.attrs
    assert "metadata" not in CodeGraphEdgeModel.__mapper__.attrs
    assert hasattr(CodeGraphEdgeModel, "relationship_metadata")

    foreign_keys = _foreign_keys(EDGES)
    source = foreign_keys["fk_code_graph_edges_source_node"]
    target = foreign_keys["fk_code_graph_edges_target_node"]
    assert [column.name for column in source.columns] == [
        "graph_id",
        "source_symbol_id",
    ]
    assert [element.target_fullname for element in source.elements] == [
        "code_graph_nodes.graph_id",
        "code_graph_nodes.symbol_id",
    ]
    assert source.ondelete == "CASCADE"
    assert [column.name for column in target.columns] == [
        "graph_id",
        "target_symbol_id",
    ]
    assert [element.target_fullname for element in target.elements] == [
        "code_graph_nodes.graph_id",
        "code_graph_nodes.symbol_id",
    ]
    assert target.ondelete == "CASCADE"

    indexes = {index.name: index for index in EDGES.indexes}
    assert [
        column.name
        for column in indexes["ix_code_graph_edges_graph_id_source_symbol_id"].columns
    ] == ["graph_id", "source_symbol_id"]
    assert [
        column.name
        for column in indexes["ix_code_graph_edges_graph_id_target_symbol_id"].columns
    ] == ["graph_id", "target_symbol_id"]


def test_code_graph_diagnostics_preserve_subject_and_order() -> None:
    assert [column.name for column in DIAGNOSTICS.primary_key.columns] == [
        "graph_id",
        "ordinal",
    ]
    for name in (
        "language",
        "message",
        "start_line",
        "start_column",
        "end_line",
        "end_column",
        "subject_id",
        "subject_type",
    ):
        assert DIAGNOSTICS.c[name].nullable is True, name
    assert DIAGNOSTICS.c.subject_id.foreign_keys == set()
    assert isinstance(DIAGNOSTICS.c.context.type, JSONB)
    assert {
        "ck_code_graph_diagnostics_subject_pair",
        "ck_code_graph_diagnostics_graph_subject_required",
        "ck_code_graph_diagnostics_context_object",
    } <= _checks(DIAGNOSTICS)


def test_enum_columns_persist_domain_values() -> None:
    expected = (
        (NODES.c.kind, SymbolKind),
        (NODES.c.language, Language),
        (EDGES.c.type, RelationshipType),
        (EDGES.c.status, ResolutionStatus),
        (DIAGNOSTICS.c.stage, DiagnosticStage),
        (DIAGNOSTICS.c.language, Language),
        (DIAGNOSTICS.c.subject_type, DiagnosticSubjectType),
    )
    for column, enum_class in expected:
        column_type = column.type
        assert isinstance(column_type, Enum)
        assert column_type.enum_class is enum_class
        assert column_type.native_enum is False
        assert column_type.create_constraint is True
        assert column_type.enums == [member.value for member in enum_class]


def test_jsonb_columns_and_reserved_attributes() -> None:
    assert isinstance(NODES.c.decorators.type, JSONB)
    assert isinstance(EDGES.c["metadata"].type, JSONB)
    assert isinstance(DIAGNOSTICS.c.context.type, JSONB)
    reserved = {"metadata", "registry"}
    for model in (
        CodeGraphModel,
        CodeGraphNodeModel,
        CodeGraphEdgeModel,
        CodeGraphDiagnosticModel,
    ):
        mapped = set(model.__mapper__.attrs.keys())
        assert mapped.isdisjoint(reserved)
