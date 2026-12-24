from collections import Counter, defaultdict
from collections.abc import Mapping
from types import MappingProxyType

from bugle.modules.code_intelligence.application.call_resolution import CallResolver
from bugle.modules.code_intelligence.application.import_resolution import (
    ImportResolver,
    Resolution,
)
from bugle.modules.code_intelligence.application.parsing import (
    ParsedFile,
    ParseResult,
)
from bugle.modules.code_intelligence.application.references import (
    ReferenceExtractor,
    RelationshipDiagnostic,
    RelationshipDiagnosticKind,
    RelationshipExtractionResult,
    SourceReferences,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    FileSymbols,
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.application.symbol_index import SymbolIndex
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    Language,
    RelationshipType,
    ResolutionStatus,
    SymbolKind,
    relationship_id,
)


class ExtractRelationships:
    """Derive containment, import and call relationships for a repository.

    Containment and imports come from extracted symbols; calls come from the
    syntax trees via the language's reference extractor.
    """

    def __init__(
        self, reference_extractors: Mapping[Language, ReferenceExtractor]
    ) -> None:
        self._reference_extractors = dict(reference_extractors)

    def extract(
        self, parse_result: ParseResult, symbol_result: SymbolExtractionResult
    ) -> RelationshipExtractionResult:
        index = SymbolIndex(symbol_result.files)
        imports = ImportResolver(index)
        files = {file.path: file for file in symbol_result.files}
        parsed_files = {parsed.path: parsed for parsed in parse_result.parsed}
        relationships: list[CodeRelationship] = []
        diagnostics: list[RelationshipDiagnostic] = []
        for path in sorted(files.keys() | parsed_files.keys()):
            file = files.get(path)
            if file is not None:
                relationships.extend(containment_relationships(file))
                relationships.extend(import_relationships(file, imports))
            parsed = parsed_files.get(path)
            if parsed is None:
                continue
            extractor = self._reference_extractors.get(parsed.language)
            if extractor is None:
                diagnostics.append(
                    _diagnostic(RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE, parsed)
                )
            elif file is None:
                diagnostics.append(
                    _diagnostic(RelationshipDiagnosticKind.MISSING_SYMBOLS, parsed)
                )
            else:
                references = extractor.extract(parsed)
                relationships.extend(
                    call_relationships(file, references, index, imports)
                )
        return RelationshipExtractionResult(
            relationships=tuple(relationships), diagnostics=tuple(diagnostics)
        )


def containment_relationships(file: FileSymbols) -> list[CodeRelationship]:
    return [
        CodeRelationship(
            id=relationship_id(
                RelationshipType.CONTAINS, symbol.parent_id, symbol.id, 0
            ),
            type=RelationshipType.CONTAINS,
            source_id=symbol.parent_id,
            target_id=symbol.id,
            path=symbol.path,
            start=symbol.start,
            end=symbol.end,
            status=ResolutionStatus.RESOLVED,
        )
        for symbol in file.symbols
        if symbol.parent_id is not None
    ]


def import_relationships(
    file: FileSymbols, imports: ImportResolver
) -> list[CodeRelationship]:
    relationships: list[CodeRelationship] = []
    for symbol in file.symbols:
        if symbol.kind is not SymbolKind.IMPORT or symbol.parent_id is None:
            continue
        resolution = imports.resolve(symbol)
        metadata = _metadata(
            import_symbol_id=symbol.id,
            local_name=symbol.name,
            import_source=symbol.import_source,
            imported_name=symbol.imported_name,
            reason=resolution.reason,
        )
        relationships.append(
            CodeRelationship(
                id=relationship_id(
                    RelationshipType.IMPORTS, symbol.parent_id, symbol.id, 0
                ),
                type=RelationshipType.IMPORTS,
                source_id=symbol.parent_id,
                target_id=_target_id(resolution),
                path=symbol.path,
                start=symbol.start,
                end=symbol.end,
                status=resolution.status,
                metadata=metadata,
            )
        )
    return relationships


def call_relationships(
    file: FileSymbols,
    references: SourceReferences,
    index: SymbolIndex,
    imports: ImportResolver,
) -> list[CodeRelationship]:
    local_bindings: defaultdict[str, set[str]] = defaultdict(set)
    for binding in references.bindings:
        scope = index.innermost_scope(file.path, binding.start)
        if scope is not None:
            local_bindings[scope.id].add(binding.name)
    resolver = CallResolver(index, imports, local_bindings)
    occurrences: Counter[tuple[str, str]] = Counter()
    relationships: list[CodeRelationship] = []
    for call in references.calls:
        caller = index.innermost_scope(file.path, call.start)
        if caller is None:
            continue
        occurrence = occurrences[(caller.id, call.callee)]
        occurrences[(caller.id, call.callee)] += 1
        resolution = resolver.resolve(call, caller)
        metadata = _metadata(
            callee=call.callee,
            name=call.name,
            receiver=call.receiver,
            constructor_call="true" if call.is_constructor_call else None,
            reason=resolution.reason,
        )
        relationships.append(
            CodeRelationship(
                id=relationship_id(
                    RelationshipType.CALLS, caller.id, call.callee, occurrence
                ),
                type=RelationshipType.CALLS,
                source_id=caller.id,
                target_id=_target_id(resolution),
                path=file.path,
                start=call.start,
                end=call.end,
                status=resolution.status,
                metadata=metadata,
            )
        )
    return relationships


def _target_id(resolution: Resolution) -> str | None:
    return resolution.target.id if resolution.target is not None else None


def _diagnostic(
    kind: RelationshipDiagnosticKind, parsed: ParsedFile
) -> RelationshipDiagnostic:
    return RelationshipDiagnostic(kind=kind, path=parsed.path, language=parsed.language)


def _metadata(**values: str | None) -> Mapping[str, str]:
    return MappingProxyType(
        {key: str(value) for key, value in values.items() if value is not None}
    )
