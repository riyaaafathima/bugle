from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from bugle.modules.code_intelligence.application.build_graph import (
    GraphBuildResult,
    GraphDiagnostic,
)
from bugle.modules.code_intelligence.application.references import (
    RelationshipDiagnostic,
    RelationshipExtractionResult,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    ExtractionDiagnostic,
    FileSymbols,
    SymbolExtractionFailure,
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    Language,
    SourcePosition,
    Symbol,
)

type JsonValue = (
    str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
)
type FrozenJson = (
    str | int | float | bool | None | tuple[FrozenJson, ...] | Mapping[str, FrozenJson]
)

SYMBOL_EXTRACTION_FAILURE = "symbol_extraction_failure"
"""Code for a file with no symbol extractor; ``SymbolExtractionFailure`` has no
kind of its own."""


class DiagnosticStage(StrEnum):
    SYMBOL_EXTRACTION = "symbol_extraction"
    RELATIONSHIP_EXTRACTION = "relationship_extraction"
    GRAPH_CONSTRUCTION = "graph_construction"


@dataclass(frozen=True, slots=True)
class StageDiagnostic:
    """A diagnostic from any code-intelligence stage, in one shape for storage.

    Fields the originating diagnostic cannot supply are ``None``; nothing is
    inferred. ``context`` holds stage-specific detail, such as the rejected
    symbol or relationship of a graph diagnostic.
    """

    stage: DiagnosticStage
    code: str
    path: str
    language: Language | None = None
    message: str | None = None
    start: SourcePosition | None = None
    end: SourcePosition | None = None
    subject_id: str | None = None
    context: Mapping[str, FrozenJson] = field(
        default_factory=lambda: MappingProxyType({})
    )

    def __post_init__(self) -> None:
        frozen = _freeze_json(self.context)
        if not isinstance(frozen, Mapping):
            raise TypeError("context must be a mapping.")
        object.__setattr__(self, "context", frozen)


def collect_stage_diagnostics(
    symbols: SymbolExtractionResult,
    relationships: RelationshipExtractionResult,
    graph: GraphBuildResult,
) -> tuple[StageDiagnostic, ...]:
    """Stages in pipeline order, each keeping its own deterministic order.

    ``SymbolExtractionResult.files`` is documented as path-sorted but the type
    itself does not enforce that, so files are ordered by path here.
    """
    return (
        *_from_symbol_extraction(symbols),
        *(_from_relationship_diagnostic(item) for item in relationships.diagnostics),
        *(_from_graph_diagnostic(item) for item in graph.diagnostics),
    )


def symbol_to_json(symbol: Symbol) -> dict[str, JsonValue]:
    return {
        "id": symbol.id,
        "name": symbol.name,
        "kind": symbol.kind.value,
        "language": symbol.language.value,
        "path": symbol.path,
        "qualified_name": symbol.qualified_name,
        "start": _position_to_json(symbol.start),
        "end": _position_to_json(symbol.end),
        "parent_id": symbol.parent_id,
        "is_async": symbol.is_async,
        "decorators": list(symbol.decorators),
        "import_source": symbol.import_source,
        "imported_name": symbol.imported_name,
    }


def relationship_to_json(relationship: CodeRelationship) -> dict[str, JsonValue]:
    return {
        "id": relationship.id,
        "type": relationship.type.value,
        "source_id": relationship.source_id,
        "target_id": relationship.target_id,
        "path": relationship.path,
        "start": _position_to_json(relationship.start),
        "end": _position_to_json(relationship.end),
        "status": relationship.status.value,
        "metadata": dict(relationship.metadata),
    }


def json_from_frozen(value: FrozenJson) -> JsonValue:
    """Turn a frozen JSON value back into ordinary dictionaries and lists."""
    if isinstance(value, Mapping):
        return {key: json_from_frozen(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [json_from_frozen(item) for item in value]
    return value


def _freeze_json(value: object) -> FrozenJson:
    """Recursively freeze JSON-compatible values.

    Dictionaries become read-only mappings and lists become tuples. Nested
    structures are frozen as well. Strings are left intact.
    """
    if isinstance(value, Mapping):
        frozen: dict[str, FrozenJson] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings.")
            frozen[key] = _freeze_json(item)
        return MappingProxyType(frozen)
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple):
        return tuple(_freeze_json(item) for item in value)
    if value is None or isinstance(value, bool | int | float):
        return value
    raise TypeError(f"Unsupported JSON value type: {type(value).__name__}.")


def _from_symbol_extraction(
    result: SymbolExtractionResult,
) -> tuple[StageDiagnostic, ...]:
    diagnostics: list[StageDiagnostic] = []
    for file in sorted(result.files, key=lambda file: file.path):
        diagnostics.extend(
            _from_extraction_diagnostic(file, diagnostic)
            for diagnostic in file.diagnostics
        )
    diagnostics.extend(_from_extraction_failure(failure) for failure in result.failures)
    return tuple(diagnostics)


def _from_extraction_diagnostic(
    file: FileSymbols, diagnostic: ExtractionDiagnostic
) -> StageDiagnostic:
    return StageDiagnostic(
        stage=DiagnosticStage.SYMBOL_EXTRACTION,
        code=diagnostic.kind.value,
        path=file.path,
        language=file.language,
        start=diagnostic.start,
        context={"node_type": diagnostic.node_type},
    )


def _from_extraction_failure(failure: SymbolExtractionFailure) -> StageDiagnostic:
    return StageDiagnostic(
        stage=DiagnosticStage.SYMBOL_EXTRACTION,
        code=SYMBOL_EXTRACTION_FAILURE,
        path=failure.path,
        language=failure.language,
        message=failure.message,
    )


def _from_relationship_diagnostic(
    diagnostic: RelationshipDiagnostic,
) -> StageDiagnostic:
    return StageDiagnostic(
        stage=DiagnosticStage.RELATIONSHIP_EXTRACTION,
        code=diagnostic.kind.value,
        path=diagnostic.path,
        language=diagnostic.language,
    )


def _from_graph_diagnostic(diagnostic: GraphDiagnostic) -> StageDiagnostic:
    symbol = diagnostic.symbol
    relationship = diagnostic.relationship
    if symbol is not None and relationship is not None:
        raise ValueError(
            "Graph diagnostic must contain exactly one subject; "
            "both symbol and relationship were set."
        )
    if symbol is None and relationship is None:
        raise ValueError(
            "Graph diagnostic must contain exactly one subject; "
            "neither symbol nor relationship was set."
        )
    if symbol is not None:
        return StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=diagnostic.kind.value,
            path=diagnostic.path,
            language=symbol.language,
            start=symbol.start,
            end=symbol.end,
            subject_id=diagnostic.subject_id,
            context={"symbol": symbol_to_json(symbol)},
        )
    if relationship is None:
        raise ValueError(
            "Graph diagnostic must contain exactly one subject; "
            "neither symbol nor relationship was set."
        )
    return StageDiagnostic(
        stage=DiagnosticStage.GRAPH_CONSTRUCTION,
        code=diagnostic.kind.value,
        path=diagnostic.path,
        start=relationship.start,
        end=relationship.end,
        subject_id=diagnostic.subject_id,
        context={"relationship": relationship_to_json(relationship)},
    )


def _position_to_json(position: SourcePosition) -> dict[str, JsonValue]:
    return {"line": position.line, "column": position.column}
