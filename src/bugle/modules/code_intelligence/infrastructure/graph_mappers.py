from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from bugle.modules.code_intelligence.application.stage_diagnostics import (
    DiagnosticStage,
    StageDiagnostic,
    json_from_frozen,
)
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    GraphEdge,
    GraphNode,
    Language,
    RelationshipType,
    ResolutionStatus,
    SourcePosition,
    Symbol,
    SymbolKind,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    CodeGraphDiagnosticModel,
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
    DiagnosticSubjectType,
)


def graph_header_to_model(
    *,
    graph_id: UUID,
    analysis_job_id: UUID,
    format_version: int,
    node_count: int,
    edge_count: int,
    diagnostic_count: int,
    created_at: datetime,
) -> CodeGraphModel:
    return CodeGraphModel(
        id=graph_id,
        analysis_job_id=analysis_job_id,
        format_version=format_version,
        node_count=node_count,
        edge_count=edge_count,
        diagnostic_count=diagnostic_count,
        created_at=created_at,
    )


def node_to_model(graph_id: UUID, node: GraphNode) -> CodeGraphNodeModel:
    symbol = node.symbol
    return CodeGraphNodeModel(
        graph_id=graph_id,
        symbol_id=symbol.id,
        name=symbol.name,
        kind=symbol.kind,
        language=symbol.language,
        path=symbol.path,
        qualified_name=symbol.qualified_name,
        start_line=symbol.start.line,
        start_column=symbol.start.column,
        end_line=symbol.end.line,
        end_column=symbol.end.column,
        parent_symbol_id=symbol.parent_id,
        is_async=symbol.is_async,
        decorators=list(symbol.decorators),
        import_source=symbol.import_source,
        imported_name=symbol.imported_name,
    )


def edge_to_model(graph_id: UUID, edge: GraphEdge) -> CodeGraphEdgeModel:
    relationship = edge.relationship
    return CodeGraphEdgeModel(
        graph_id=graph_id,
        relationship_id=relationship.id,
        type=relationship.type,
        source_symbol_id=relationship.source_id,
        target_symbol_id=relationship.target_id,
        path=relationship.path,
        start_line=relationship.start.line,
        start_column=relationship.start.column,
        end_line=relationship.end.line,
        end_column=relationship.end.column,
        status=relationship.status,
        relationship_metadata=dict(relationship.metadata),
    )


def diagnostic_to_model(
    graph_id: UUID, ordinal: int, diagnostic: StageDiagnostic
) -> CodeGraphDiagnosticModel:
    context = json_from_frozen(diagnostic.context)
    if not isinstance(context, dict):
        raise TypeError("Diagnostic context must be a JSON object.")
    return CodeGraphDiagnosticModel(
        graph_id=graph_id,
        ordinal=ordinal,
        stage=diagnostic.stage,
        code=diagnostic.code,
        path=diagnostic.path,
        language=diagnostic.language,
        message=diagnostic.message,
        start_line=_line(diagnostic.start),
        start_column=_column(diagnostic.start),
        end_line=_line(diagnostic.end),
        end_column=_column(diagnostic.end),
        subject_id=diagnostic.subject_id,
        subject_type=_subject_type(diagnostic),
        context=context,
    )


def node_to_domain(model: CodeGraphNodeModel) -> GraphNode:
    _require_text(model.symbol_id, "symbol_id")
    _require_text(model.name, "name")
    _require_text(model.path, "path")
    _require_text(model.qualified_name, "qualified_name")
    _require_span(
        model.start_line, model.start_column, model.end_line, model.end_column
    )
    return GraphNode(
        Symbol(
            id=model.symbol_id,
            name=model.name,
            kind=SymbolKind(model.kind),
            language=Language(model.language),
            path=model.path,
            qualified_name=model.qualified_name,
            start=SourcePosition(model.start_line, model.start_column),
            end=SourcePosition(model.end_line, model.end_column),
            parent_id=model.parent_symbol_id,
            is_async=model.is_async,
            decorators=_decorators(model.decorators),
            import_source=model.import_source,
            imported_name=model.imported_name,
        )
    )


def edge_to_domain(model: CodeGraphEdgeModel) -> GraphEdge:
    _require_text(model.relationship_id, "relationship_id")
    _require_text(model.source_symbol_id, "source_symbol_id")
    _require_text(model.path, "path")
    _require_span(
        model.start_line, model.start_column, model.end_line, model.end_column
    )
    return GraphEdge(
        CodeRelationship(
            id=model.relationship_id,
            type=RelationshipType(model.type),
            source_id=model.source_symbol_id,
            target_id=model.target_symbol_id,
            path=model.path,
            start=SourcePosition(model.start_line, model.start_column),
            end=SourcePosition(model.end_line, model.end_column),
            status=ResolutionStatus(model.status),
            metadata=MappingProxyType(_metadata(model.relationship_metadata)),
        )
    )


def diagnostic_to_domain(model: CodeGraphDiagnosticModel) -> StageDiagnostic:
    return StageDiagnostic(
        stage=DiagnosticStage(model.stage),
        code=model.code,
        path=model.path,
        language=None if model.language is None else Language(model.language),
        message=model.message,
        start=_position(model.start_line, model.start_column),
        end=_position(model.end_line, model.end_column),
        subject_id=model.subject_id,
        context=model.context,
    )


def _subject_type(diagnostic: StageDiagnostic) -> DiagnosticSubjectType | None:
    if diagnostic.subject_id is None:
        return None
    has_symbol = "symbol" in diagnostic.context
    has_relationship = "relationship" in diagnostic.context
    if has_symbol == has_relationship:
        raise ValueError(
            "A diagnostic with a subject ID must record exactly one of "
            "symbol or relationship in its context."
        )
    if has_symbol:
        return DiagnosticSubjectType.SYMBOL
    return DiagnosticSubjectType.RELATIONSHIP


def _line(position: SourcePosition | None) -> int | None:
    return None if position is None else position.line


def _column(position: SourcePosition | None) -> int | None:
    return None if position is None else position.column


def _position(line: int | None, column: int | None) -> SourcePosition | None:
    if line is None and column is None:
        return None
    if line is None or column is None:
        raise ValueError("Stored source positions must include both line and column.")
    _require_coordinate(line, "line")
    _require_coordinate(column, "column")
    return SourcePosition(line, column)


def _require_text(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"Stored {field} is missing or malformed.")
    if value == "":
        raise ValueError(f"Stored {field} is missing or malformed.")


def _require_coordinate(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Stored {field} is not a valid source position.")
    if value < 0:
        raise ValueError(f"Stored {field} is not a valid source position.")


def _require_span(
    start_line: object, start_column: object, end_line: object, end_column: object
) -> None:
    _require_coordinate(start_line, "start_line")
    _require_coordinate(start_column, "start_column")
    _require_coordinate(end_line, "end_line")
    _require_coordinate(end_column, "end_column")
    if (end_line, end_column) < (start_line, start_column):
        raise ValueError("Stored source end is before start.")


def _decorators(value: object) -> tuple[str, ...]:
    if not isinstance(value, list | tuple) or any(
        not isinstance(item, str) for item in value
    ):
        raise TypeError("Stored decorators must be a list of strings.")
    return tuple(value)


def _metadata(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise TypeError("Stored relationship metadata must be an object.")
    metadata: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, str):
            raise TypeError("Stored relationship metadata must map strings to strings.")
        metadata[key] = item
    return metadata
