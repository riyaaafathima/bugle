import re
from collections.abc import Mapping, Sequence

from bugle.modules.code_intelligence.application.exceptions import (
    CorruptCodeGraphError,
    UnsupportedGraphFormatError,
)
from bugle.modules.code_intelligence.application.graph_store import (
    SUPPORTED_GRAPH_FORMAT_VERSIONS,
)
from bugle.modules.code_intelligence.application.stage_diagnostics import (
    SYMBOL_EXTRACTION_FAILURE,
    DiagnosticStage,
    StageDiagnostic,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    ExtractionDiagnosticKind,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    Language,
    RelationshipType,
    ResolutionStatus,
    SymbolKind,
)
from bugle.modules.code_intelligence.infrastructure.graph_mappers import (
    diagnostic_to_domain,
    edge_to_domain,
    node_to_domain,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    DIAGNOSTIC_CODE_MAX_LENGTH,
    CodeGraphDiagnosticModel,
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
    DiagnosticSubjectType,
)

_HEX_ID = re.compile(r"^[0-9a-f]{32}$")
_DIAGNOSTIC_CODE = re.compile(r"^[a-z][a-z0-9_]*$")
_SYMBOL_CONTEXT_KEYS = frozenset(
    {
        "id",
        "name",
        "kind",
        "language",
        "path",
        "qualified_name",
        "start",
        "end",
        "parent_id",
        "is_async",
        "decorators",
        "import_source",
        "imported_name",
    }
)
_RELATIONSHIP_CONTEXT_KEYS = frozenset(
    {
        "id",
        "type",
        "source_id",
        "target_id",
        "path",
        "start",
        "end",
        "status",
        "metadata",
    }
)
_SUBJECT_KEYS = frozenset({"symbol", "relationship"})
_CORRUPT_ERRORS = (TypeError, ValueError, KeyError, LookupError)


def reconstruct_code_graph(
    header: CodeGraphModel,
    nodes: Sequence[CodeGraphNodeModel],
    edges: Sequence[CodeGraphEdgeModel],
) -> CodeGraph:
    """Rebuild a domain graph from persisted header, node and edge rows.

    Graph invariants are enforced by the existing ``CodeGraph`` constructor.
    Unsupported format versions stay ``UnsupportedGraphFormatError``. Invalid
    persisted data becomes ``CorruptCodeGraphError`` with the original cause.
    """
    node_rows = tuple(nodes)
    edge_rows = tuple(edges)
    if header.format_version not in SUPPORTED_GRAPH_FORMAT_VERSIONS:
        raise UnsupportedGraphFormatError(header.format_version)
    try:
        _require_matching_rows(header, node_rows, edge_rows)
        return CodeGraph(
            (node_to_domain(node) for node in node_rows),
            (edge_to_domain(edge) for edge in edge_rows),
        )
    except (CorruptCodeGraphError, UnsupportedGraphFormatError):
        raise
    except _CORRUPT_ERRORS as exc:
        raise CorruptCodeGraphError(header.id) from exc


def reconstruct_stage_diagnostics(
    header: CodeGraphModel,
    diagnostics: Sequence[CodeGraphDiagnosticModel],
) -> tuple[StageDiagnostic, ...]:
    """Rebuild stored diagnostics in ordinal order without repairing bad rows."""
    rows = tuple(diagnostics)
    try:
        _require_diagnostic_sequence(header, rows)
        return tuple(_reconstruct_diagnostic(row) for row in rows)
    except CorruptCodeGraphError:
        raise
    except _CORRUPT_ERRORS as exc:
        raise CorruptCodeGraphError(header.id) from exc


def _require_matching_rows(
    header: CodeGraphModel,
    nodes: tuple[CodeGraphNodeModel, ...],
    edges: tuple[CodeGraphEdgeModel, ...],
) -> None:
    if len(nodes) != header.node_count or len(edges) != header.edge_count:
        raise ValueError(
            f"Stored graph {header.id} is incomplete: expected "
            f"{header.node_count} nodes and {header.edge_count} edges."
        )
    if any(node.graph_id != header.id for node in nodes) or any(
        edge.graph_id != header.id for edge in edges
    ):
        raise ValueError(f"Stored graph {header.id} includes rows from another graph.")


def _require_diagnostic_sequence(
    header: CodeGraphModel,
    diagnostics: tuple[CodeGraphDiagnosticModel, ...],
) -> None:
    if len(diagnostics) != header.diagnostic_count:
        raise ValueError(
            f"Stored graph {header.id} is incomplete: expected "
            f"{header.diagnostic_count} diagnostics."
        )
    seen: set[int] = set()
    for index, row in enumerate(diagnostics):
        if row.graph_id != header.id:
            raise ValueError(
                f"Stored graph {header.id} includes rows from another graph."
            )
        if not isinstance(row.ordinal, int) or isinstance(row.ordinal, bool):
            raise TypeError("Stored diagnostic ordinal is malformed.")
        if row.ordinal in seen:
            raise ValueError("Stored diagnostic ordinals must be unique.")
        if row.ordinal != index:
            raise ValueError(
                "Stored diagnostic ordinals must start at zero and be contiguous."
            )
        seen.add(row.ordinal)


def _reconstruct_diagnostic(row: CodeGraphDiagnosticModel) -> StageDiagnostic:
    _require_code(row.code)
    _require_text(row.path, "path")
    if row.message is not None and not isinstance(row.message, str):
        raise TypeError("Stored diagnostic message is malformed.")
    _require_optional_span(row)
    _require_subject_id(row.subject_id)
    subject_type = (
        None if row.subject_type is None else DiagnosticSubjectType(row.subject_type)
    )
    _require_context_object(row.context)
    diagnostic = diagnostic_to_domain(row)
    _require_stage_contract(diagnostic, subject_type)
    return diagnostic


def _require_stage_contract(
    diagnostic: StageDiagnostic,
    subject_type: DiagnosticSubjectType | None,
) -> None:
    context = diagnostic.context
    if diagnostic.stage is DiagnosticStage.GRAPH_CONSTRUCTION:
        _require_graph_subject(diagnostic, subject_type, context)
        return
    if diagnostic.subject_id is not None or subject_type is not None:
        raise ValueError("Extraction diagnostics must not record a subject.")
    if _SUBJECT_KEYS & context.keys():
        raise ValueError("Extraction diagnostics must not record a subject payload.")
    if diagnostic.stage is DiagnosticStage.SYMBOL_EXTRACTION:
        _require_symbol_extraction_context(diagnostic.code, context)
        return
    if context:
        raise ValueError(
            "Relationship-extraction diagnostics must store an empty context."
        )


def _require_symbol_extraction_context(
    code: str, context: Mapping[str, object]
) -> None:
    if code == ExtractionDiagnosticKind.UNNAMED_DECLARATION:
        node_type = context.get("node_type")
        if not isinstance(node_type, str) or node_type == "":
            raise ValueError(
                "Unnamed-declaration diagnostics must record a node_type string."
            )
        return
    if code == SYMBOL_EXTRACTION_FAILURE and context:
        raise ValueError(
            "Symbol-extraction failures must store an empty diagnostic context."
        )


def _require_graph_subject(
    diagnostic: StageDiagnostic,
    subject_type: DiagnosticSubjectType | None,
    context: Mapping[str, object],
) -> None:
    if diagnostic.subject_id is None or subject_type is None:
        raise ValueError("Graph-construction diagnostics must record a subject.")
    present = _SUBJECT_KEYS & context.keys()
    if present != {subject_type.value}:
        raise ValueError(
            "Graph-construction context must contain exactly the matching subject."
        )
    payload = context[subject_type.value]
    if not isinstance(payload, Mapping):
        raise TypeError("Stored diagnostic subject payload must be an object.")
    if subject_type is DiagnosticSubjectType.SYMBOL:
        _require_serialized_symbol(payload, diagnostic.subject_id)
        return
    _require_serialized_relationship(payload, diagnostic.subject_id)


def _require_serialized_symbol(payload: Mapping[str, object], subject_id: str) -> None:
    missing = _SYMBOL_CONTEXT_KEYS - payload.keys()
    if missing:
        raise ValueError("Stored symbol context is missing required fields.")
    if payload["id"] != subject_id:
        raise ValueError("Stored symbol context ID does not match subject_id.")
    _require_text(payload["name"], "symbol.name")
    SymbolKind(payload["kind"])
    Language(payload["language"])
    _require_text(payload["path"], "symbol.path")
    _require_text(payload["qualified_name"], "symbol.qualified_name")
    _require_json_position(payload["start"], "symbol.start")
    _require_json_position(payload["end"], "symbol.end")
    if payload["parent_id"] is not None:
        _require_subject_id(payload["parent_id"])
    if not isinstance(payload["is_async"], bool):
        raise TypeError("Stored symbol context is_async is malformed.")
    decorators = payload["decorators"]
    if not isinstance(decorators, list | tuple) or any(
        not isinstance(item, str) for item in decorators
    ):
        raise TypeError("Stored symbol context decorators are malformed.")
    for field in ("import_source", "imported_name"):
        value = payload[field]
        if value is not None and not isinstance(value, str):
            raise TypeError(f"Stored symbol context {field} is malformed.")


def _require_serialized_relationship(
    payload: Mapping[str, object], subject_id: str
) -> None:
    missing = _RELATIONSHIP_CONTEXT_KEYS - payload.keys()
    if missing:
        raise ValueError("Stored relationship context is missing required fields.")
    if payload["id"] != subject_id:
        raise ValueError("Stored relationship context ID does not match subject_id.")
    RelationshipType(payload["type"])
    _require_subject_id(payload["source_id"])
    if payload["target_id"] is not None:
        _require_subject_id(payload["target_id"])
    _require_text(payload["path"], "relationship.path")
    _require_json_position(payload["start"], "relationship.start")
    _require_json_position(payload["end"], "relationship.end")
    ResolutionStatus(payload["status"])
    metadata = payload["metadata"]
    if not isinstance(metadata, Mapping) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in metadata.items()
    ):
        raise TypeError("Stored relationship context metadata is malformed.")


def _require_context_object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError("Stored diagnostic context must be a JSON object.")
    return value


def _require_code(value: object) -> None:
    if not isinstance(value, str):
        raise TypeError("Stored diagnostic code is malformed.")
    if (
        _DIAGNOSTIC_CODE.fullmatch(value) is None
        or len(value) > DIAGNOSTIC_CODE_MAX_LENGTH
    ):
        raise ValueError("Stored diagnostic code is malformed.")


def _require_text(value: object, field: str) -> None:
    if not isinstance(value, str) or value == "":
        raise ValueError(f"Stored {field} is missing or malformed.")


def _require_subject_id(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, str) or _HEX_ID.fullmatch(value) is None:
        raise ValueError("Stored subject ID is malformed.")


def _require_optional_span(row: CodeGraphDiagnosticModel) -> None:
    start = _optional_position(row.start_line, row.start_column, "start")
    end = _optional_position(row.end_line, row.end_column, "end")
    if end is not None and start is None:
        raise ValueError("Stored diagnostic end requires a start position.")
    if start is not None and end is not None and end < start:
        raise ValueError("Stored diagnostic end is before start.")


def _optional_position(
    line: object, column: object, label: str
) -> tuple[int, int] | None:
    if line is None and column is None:
        return None
    if line is None or column is None:
        raise ValueError(f"Stored diagnostic {label} must include line and column.")
    return (_require_coordinate(line, label), _require_coordinate(column, label))


def _require_json_position(value: object, field: str) -> None:
    if not isinstance(value, Mapping):
        raise TypeError(f"Stored {field} is malformed.")
    _require_coordinate(value.get("line"), f"{field}.line")
    _require_coordinate(value.get("column"), f"{field}.column")


def _require_coordinate(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Stored {field} is not a valid source position.")
    return value
