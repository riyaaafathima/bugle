import dataclasses
from collections.abc import Mapping
from types import MappingProxyType

import pytest
from source_fixtures import JAVASCRIPT_SOURCE, PYTHON_SOURCE, TYPESCRIPT_SOURCE

from bugle.modules.code_intelligence.application import (
    SYMBOL_EXTRACTION_FAILURE,
    DiagnosticStage,
    ExtractionDiagnostic,
    ExtractionDiagnosticKind,
    ExtractRelationships,
    ExtractSymbols,
    FileSymbols,
    GraphBuilder,
    GraphBuildResult,
    GraphDiagnostic,
    GraphDiagnosticKind,
    ParseResult,
    ReferenceExtractor,
    RelationshipDiagnostic,
    RelationshipDiagnosticKind,
    RelationshipExtractionResult,
    StageDiagnostic,
    SymbolExtractionFailure,
    SymbolExtractionResult,
    SymbolExtractor,
    collect_stage_diagnostics,
    json_from_frozen,
    relationship_to_json,
    symbol_to_json,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    CodeRelationship,
    DiscoveredFile,
    Language,
    RelationshipType,
    ResolutionStatus,
    SourcePosition,
    Symbol,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)

PARSER = TreeSitterParser()
UNNAMED_JS = "class Shape { () {} }\n"
REPOSITORY = {
    "api/payments.py": PYTHON_SOURCE,
    "web/cart.js": JAVASCRIPT_SOURCE,
    "web/repository.ts": TYPESCRIPT_SOURCE,
}


def parse_files(files: Mapping[str, str]) -> ParseResult:
    parsed = tuple(
        PARSER.parse(
            DiscoveredFile(
                path=path,
                size_bytes=len(source.encode()),
                extension=file_extension(path),
                language=detect_language(path),
            ),
            source.encode(),
        )
        for path, source in files.items()
    )
    return ParseResult(parsed=parsed, failures=())


def extract(
    files: Mapping[str, str],
    *,
    symbol_extractors: Mapping[Language, SymbolExtractor] | None = None,
    reference_extractors: Mapping[Language, ReferenceExtractor] | None = None,
) -> tuple[SymbolExtractionResult, RelationshipExtractionResult]:
    parse_result = parse_files(files)
    symbols = ExtractSymbols(
        default_symbol_extractors() if symbol_extractors is None else symbol_extractors
    ).extract(parse_result)
    relationships = ExtractRelationships(
        default_reference_extractors()
        if reference_extractors is None
        else reference_extractors
    ).extract(parse_result, symbols)
    return symbols, relationships


def empty_graph() -> GraphBuildResult:
    return GraphBuildResult(graph=CodeGraph(), diagnostics=())


def collect(
    symbols: SymbolExtractionResult,
    relationships: RelationshipExtractionResult | None = None,
    graph: GraphBuildResult | None = None,
) -> tuple[StageDiagnostic, ...]:
    return collect_stage_diagnostics(
        symbols,
        relationships
        if relationships is not None
        else RelationshipExtractionResult(relationships=(), diagnostics=()),
        graph if graph is not None else empty_graph(),
    )


def unnamed_file() -> FileSymbols:
    parsed = PARSER.parse(
        DiscoveredFile(
            path="missing.js",
            size_bytes=len(UNNAMED_JS.encode()),
            extension=".js",
            language=Language.JAVASCRIPT,
        ),
        UNNAMED_JS.encode(),
    )
    return default_symbol_extractors()[parsed.language].extract(parsed)


def symbol_named(symbols: SymbolExtractionResult, qualified_name: str) -> Symbol:
    matches = [
        symbol
        for file in symbols.files
        for symbol in file.symbols
        if symbol.qualified_name == qualified_name
    ]
    assert len(matches) == 1, matches
    return matches[0]


def relationship_of(
    relationships: RelationshipExtractionResult, relationship_type: RelationshipType
) -> CodeRelationship:
    matches = [
        item for item in relationships.relationships if item.type is relationship_type
    ]
    assert matches
    return matches[0]


SYMBOLS, RELATIONSHIPS = extract(REPOSITORY)


class TestSourceMapping:
    def test_unnamed_declaration_uses_file_path_language_and_node_type(self) -> None:
        file = unnamed_file()
        [source] = file.diagnostics

        [diagnostic] = collect(SymbolExtractionResult(files=(file,), failures=()))

        assert diagnostic == StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code=ExtractionDiagnosticKind.UNNAMED_DECLARATION.value,
            path=file.path,
            language=file.language,
            start=source.start,
            context={"node_type": source.node_type},
        )
        assert diagnostic.message is None
        assert diagnostic.end is None
        assert diagnostic.subject_id is None
        assert json_from_frozen(diagnostic.context) == {
            "node_type": "method_definition"
        }

    def test_symbol_extraction_failure_keeps_path_language_and_message(self) -> None:
        symbols, _ = extract(
            REPOSITORY,
            symbol_extractors={
                Language.PYTHON: default_symbol_extractors()[Language.PYTHON]
            },
        )
        failure = symbols.failures[0]

        diagnostics = collect(symbols)

        mapped = [
            item for item in diagnostics if item.code == SYMBOL_EXTRACTION_FAILURE
        ]
        assert mapped
        assert mapped[0] == StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code=SYMBOL_EXTRACTION_FAILURE,
            path=failure.path,
            language=failure.language,
            message=failure.message,
        )
        assert mapped[0].start is None
        assert mapped[0].end is None
        assert mapped[0].subject_id is None
        assert json_from_frozen(mapped[0].context) == {}

    def test_relationship_diagnostics_keep_code_path_and_language(self) -> None:
        _, relationships = extract(
            REPOSITORY,
            reference_extractors={
                Language.PYTHON: default_reference_extractors()[Language.PYTHON]
            },
        )
        extra = PARSER.parse(
            DiscoveredFile(
                path="extra.py",
                size_bytes=8,
                extension=".py",
                language=Language.PYTHON,
            ),
            b"print()\n",
        )
        missing = ExtractRelationships(default_reference_extractors()).extract(
            ParseResult(parsed=(extra,), failures=()),
            SYMBOLS,
        )
        sources = (*relationships.diagnostics, *missing.diagnostics)

        diagnostics = collect(
            SYMBOLS,
            RelationshipExtractionResult(relationships=(), diagnostics=sources),
        )

        relationship_diagnostics = [
            item
            for item in diagnostics
            if item.stage is DiagnosticStage.RELATIONSHIP_EXTRACTION
        ]
        assert [item.code for item in relationship_diagnostics] == [
            source.kind.value for source in sources
        ]
        assert [
            (item.path, item.language, item.message, item.start, item.end)
            for item in relationship_diagnostics
        ] == [(source.path, source.language, None, None, None) for source in sources]
        assert {item.code for item in relationship_diagnostics} == {
            RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE.value,
            RelationshipDiagnosticKind.MISSING_SYMBOLS.value,
        }

    def test_symbol_graph_diagnostic_keeps_language_span_and_full_symbol(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        source = GraphDiagnostic(
            GraphDiagnosticKind.ORPHAN_NODE,
            payment.id,
            payment.path,
            symbol=payment,
        )

        [diagnostic] = collect(
            SymbolExtractionResult(files=(), failures=()),
            graph=GraphBuildResult(graph=CodeGraph(), diagnostics=(source,)),
        )

        assert diagnostic.stage is DiagnosticStage.GRAPH_CONSTRUCTION
        assert diagnostic.code == GraphDiagnosticKind.ORPHAN_NODE.value
        assert diagnostic.path == payment.path
        assert diagnostic.language is payment.language
        assert diagnostic.start == payment.start
        assert diagnostic.end == payment.end
        assert diagnostic.subject_id == payment.id
        assert diagnostic.message is None
        assert json_from_frozen(diagnostic.context) == {
            "symbol": symbol_to_json(payment)
        }

    def test_relationship_graph_diagnostic_has_no_language(self) -> None:
        call = relationship_of(RELATIONSHIPS, RelationshipType.CALLS)
        source = GraphDiagnostic(
            GraphDiagnosticKind.MISSING_TARGET_NODE,
            call.id,
            call.path,
            relationship=call,
        )

        [diagnostic] = collect(
            SymbolExtractionResult(files=(), failures=()),
            graph=GraphBuildResult(graph=CodeGraph(), diagnostics=(source,)),
        )

        assert diagnostic.stage is DiagnosticStage.GRAPH_CONSTRUCTION
        assert diagnostic.code == GraphDiagnosticKind.MISSING_TARGET_NODE.value
        assert diagnostic.path == call.path
        assert diagnostic.language is None
        assert diagnostic.start == call.start
        assert diagnostic.end == call.end
        assert diagnostic.subject_id == call.id
        assert diagnostic.message is None
        assert json_from_frozen(diagnostic.context) == {
            "relationship": relationship_to_json(call)
        }


class TestSerialization:
    def test_symbol_to_json_includes_every_symbol_field(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        settle = symbol_named(SYMBOLS, "api.payments.settle")
        imported = next(
            symbol
            for file in SYMBOLS.files
            for symbol in file.symbols
            if symbol.kind.value == "import" and symbol.path == "web/cart.js"
        )

        assert symbol_to_json(payment) == {
            "id": payment.id,
            "name": payment.name,
            "kind": payment.kind.value,
            "language": payment.language.value,
            "path": payment.path,
            "qualified_name": payment.qualified_name,
            "start": {"line": payment.start.line, "column": payment.start.column},
            "end": {"line": payment.end.line, "column": payment.end.column},
            "parent_id": payment.parent_id,
            "is_async": payment.is_async,
            "decorators": list(payment.decorators),
            "import_source": payment.import_source,
            "imported_name": payment.imported_name,
        }
        assert payment.decorators == ("dataclass",)
        assert settle.is_async is True
        assert symbol_to_json(settle)["is_async"] is True
        assert imported.import_source == "./format.js"
        assert symbol_to_json(imported)["import_source"] == "./format.js"
        assert symbol_to_json(imported)["imported_name"] == "format"

    def test_relationship_to_json_includes_every_relationship_field(self) -> None:
        unresolved = next(
            item
            for item in RELATIONSHIPS.relationships
            if item.status is ResolutionStatus.UNRESOLVED
        )

        assert relationship_to_json(unresolved) == {
            "id": unresolved.id,
            "type": unresolved.type.value,
            "source_id": unresolved.source_id,
            "target_id": unresolved.target_id,
            "path": unresolved.path,
            "start": {
                "line": unresolved.start.line,
                "column": unresolved.start.column,
            },
            "end": {"line": unresolved.end.line, "column": unresolved.end.column},
            "status": unresolved.status.value,
            "metadata": dict(unresolved.metadata),
        }
        assert unresolved.metadata


class TestGraphSubjectValidation:
    def test_neither_subject_is_rejected(self) -> None:
        diagnostic = GraphDiagnostic(GraphDiagnosticKind.ORPHAN_NODE, "abc", "app.py")

        with pytest.raises(ValueError, match="neither symbol nor relationship"):
            collect(
                SymbolExtractionResult(files=(), failures=()),
                graph=GraphBuildResult(graph=CodeGraph(), diagnostics=(diagnostic,)),
            )

    def test_both_subjects_are_rejected(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        call = relationship_of(RELATIONSHIPS, RelationshipType.CALLS)
        diagnostic = GraphDiagnostic(
            GraphDiagnosticKind.CONFLICTING_NODE,
            payment.id,
            payment.path,
            symbol=payment,
            relationship=call,
        )

        with pytest.raises(ValueError, match="both symbol and relationship"):
            collect(
                SymbolExtractionResult(files=(), failures=()),
                graph=GraphBuildResult(graph=CodeGraph(), diagnostics=(diagnostic,)),
            )

    def test_symbol_only_and_relationship_only_subjects_are_accepted(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        call = relationship_of(RELATIONSHIPS, RelationshipType.CALLS)
        graph = GraphBuildResult(
            graph=CodeGraph(),
            diagnostics=(
                GraphDiagnostic(
                    GraphDiagnosticKind.DUPLICATE_NODE,
                    payment.id,
                    payment.path,
                    symbol=payment,
                ),
                GraphDiagnostic(
                    GraphDiagnosticKind.DUPLICATE_EDGE,
                    call.id,
                    call.path,
                    relationship=call,
                ),
            ),
        )

        diagnostics = collect(
            SymbolExtractionResult(files=(), failures=()), graph=graph
        )

        assert [item.code for item in diagnostics] == [
            GraphDiagnosticKind.DUPLICATE_NODE.value,
            GraphDiagnosticKind.DUPLICATE_EDGE.value,
        ]
        assert diagnostics[0].language is payment.language
        assert diagnostics[1].language is None


class TestOrdering:
    def test_diagnostics_follow_stage_and_file_order(self) -> None:
        later = FileSymbols(
            path="z.py",
            language=Language.PYTHON,
            symbols=(),
            diagnostics=(
                ExtractionDiagnostic(
                    ExtractionDiagnosticKind.UNNAMED_DECLARATION,
                    "function_definition",
                    SourcePosition(1, 0),
                ),
            ),
        )
        earlier = FileSymbols(
            path="a.py",
            language=Language.PYTHON,
            symbols=(),
            diagnostics=(
                ExtractionDiagnostic(
                    ExtractionDiagnosticKind.UNNAMED_DECLARATION,
                    "class_definition",
                    SourcePosition(0, 0),
                ),
                ExtractionDiagnostic(
                    ExtractionDiagnosticKind.UNNAMED_DECLARATION,
                    "function_definition",
                    SourcePosition(2, 4),
                ),
            ),
        )
        symbols = SymbolExtractionResult(
            files=(later, earlier),
            failures=(
                SymbolExtractionFailure(
                    path="m.go",
                    language=Language.GO,
                    message="No symbol extractor is available for go files.",
                ),
                SymbolExtractionFailure(
                    path="b.rb",
                    language=Language.RUBY,
                    message="No symbol extractor is available for ruby files.",
                ),
            ),
        )
        relationships = RelationshipExtractionResult(
            relationships=(),
            diagnostics=(
                RelationshipDiagnostic(
                    RelationshipDiagnosticKind.MISSING_SYMBOLS,
                    "extra.py",
                    Language.PYTHON,
                ),
                RelationshipDiagnostic(
                    RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE,
                    "web/cart.ts",
                    Language.TYPESCRIPT,
                ),
            ),
        )
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        call = relationship_of(RELATIONSHIPS, RelationshipType.CALLS)
        graph = GraphBuildResult(
            graph=CodeGraph(),
            diagnostics=(
                GraphDiagnostic(
                    GraphDiagnosticKind.ORPHAN_NODE,
                    payment.id,
                    payment.path,
                    symbol=payment,
                ),
                GraphDiagnostic(
                    GraphDiagnosticKind.MISSING_SOURCE_NODE,
                    call.id,
                    call.path,
                    relationship=call,
                ),
            ),
        )

        diagnostics = collect(symbols, relationships, graph)

        assert [
            (item.stage, item.code, item.path, item.start) for item in diagnostics
        ] == [
            (
                DiagnosticStage.SYMBOL_EXTRACTION,
                ExtractionDiagnosticKind.UNNAMED_DECLARATION.value,
                "a.py",
                SourcePosition(0, 0),
            ),
            (
                DiagnosticStage.SYMBOL_EXTRACTION,
                ExtractionDiagnosticKind.UNNAMED_DECLARATION.value,
                "a.py",
                SourcePosition(2, 4),
            ),
            (
                DiagnosticStage.SYMBOL_EXTRACTION,
                ExtractionDiagnosticKind.UNNAMED_DECLARATION.value,
                "z.py",
                SourcePosition(1, 0),
            ),
            (
                DiagnosticStage.SYMBOL_EXTRACTION,
                SYMBOL_EXTRACTION_FAILURE,
                "m.go",
                None,
            ),
            (
                DiagnosticStage.SYMBOL_EXTRACTION,
                SYMBOL_EXTRACTION_FAILURE,
                "b.rb",
                None,
            ),
            (
                DiagnosticStage.RELATIONSHIP_EXTRACTION,
                RelationshipDiagnosticKind.MISSING_SYMBOLS.value,
                "extra.py",
                None,
            ),
            (
                DiagnosticStage.RELATIONSHIP_EXTRACTION,
                RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE.value,
                "web/cart.ts",
                None,
            ),
            (
                DiagnosticStage.GRAPH_CONSTRUCTION,
                GraphDiagnosticKind.ORPHAN_NODE.value,
                payment.path,
                payment.start,
            ),
            (
                DiagnosticStage.GRAPH_CONSTRUCTION,
                GraphDiagnosticKind.MISSING_SOURCE_NODE.value,
                call.path,
                call.start,
            ),
        ]

    def test_real_pipeline_diagnostics_are_collected_in_stage_order(self) -> None:
        unnamed = unnamed_file()
        symbols, relationships = extract(
            {**REPOSITORY, unnamed.path: UNNAMED_JS},
            symbol_extractors={
                Language.PYTHON: default_symbol_extractors()[Language.PYTHON],
                Language.JAVASCRIPT: default_symbol_extractors()[Language.JAVASCRIPT],
            },
            reference_extractors={
                Language.PYTHON: default_reference_extractors()[Language.PYTHON],
                Language.JAVASCRIPT: default_reference_extractors()[
                    Language.JAVASCRIPT
                ],
            },
        )
        models = next(file for file in SYMBOLS.files if file.path == "api/payments.py")
        graph = GraphBuilder().build(
            SymbolExtractionResult(
                files=(*symbols.files, models), failures=symbols.failures
            ),
            relationships,
        )

        diagnostics = collect_stage_diagnostics(symbols, relationships, graph)
        stages = [item.stage for item in diagnostics]

        assert unnamed.diagnostics
        assert symbols.failures
        assert relationships.diagnostics
        assert graph.diagnostics
        assert stages == sorted(stages, key=list(DiagnosticStage).index)
        unnamed_mapped = [
            item
            for item in diagnostics
            if item.code == ExtractionDiagnosticKind.UNNAMED_DECLARATION.value
        ]
        assert unnamed_mapped[0].path == unnamed.path
        assert (
            unnamed_mapped[0].context["node_type"] == unnamed.diagnostics[0].node_type
        )


class TestJsonThawing:
    def test_root_dictionary_is_an_ordinary_dict(self) -> None:
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code=ExtractionDiagnosticKind.UNNAMED_DECLARATION.value,
            path="missing.js",
            context={"node_type": "method_definition"},
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        assert thawed == {"node_type": "method_definition"}
        thawed["node_type"] = "changed"
        assert thawed["node_type"] == "changed"

    def test_nested_dictionaries_become_ordinary_dicts(self) -> None:
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=GraphDiagnosticKind.ORPHAN_NODE.value,
            path="api/payments.py",
            context={"symbol": {"start": {"line": 4, "column": 0}}},
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        symbol = thawed["symbol"]
        assert type(symbol) is dict
        start = symbol["start"]
        assert type(start) is dict
        start["line"] = 99
        assert start["line"] == 99

    def test_nested_tuples_become_lists(self) -> None:
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=GraphDiagnosticKind.ORPHAN_NODE.value,
            path="api/payments.py",
            context={"decorators": ["dataclass", "final"]},
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        decorators = thawed["decorators"]
        assert type(decorators) is list
        assert decorators == ["dataclass", "final"]
        decorators.append("override")
        assert decorators == ["dataclass", "final", "override"]

    def test_dictionaries_inside_tuples_become_dicts_inside_lists(self) -> None:
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=GraphDiagnosticKind.ORPHAN_NODE.value,
            path="api/payments.py",
            context={"notes": [{"kind": "orphan"}, {"kind": "duplicate"}]},
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        notes = thawed["notes"]
        assert type(notes) is list
        assert type(notes[0]) is dict
        assert type(notes[1]) is dict
        notes[0]["kind"] = "changed"
        assert notes[0]["kind"] == "changed"

    def test_nested_structures_with_dictionaries_and_lists(self) -> None:
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=GraphDiagnosticKind.ORPHAN_NODE.value,
            path="api/payments.py",
            context={
                "symbol": {
                    "decorators": ["dataclass"],
                    "start": {"line": 4, "column": 0},
                    "groups": [{"names": ["Payment", "Status"]}],
                }
            },
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        symbol = thawed["symbol"]
        assert type(symbol) is dict
        assert type(symbol["decorators"]) is list
        assert type(symbol["start"]) is dict
        groups = symbol["groups"]
        assert type(groups) is list
        assert type(groups[0]) is dict
        assert type(groups[0]["names"]) is list
        groups[0]["names"].append("Order")
        assert groups[0]["names"] == ["Payment", "Status", "Order"]

    def test_symbol_context_thaws_decorators_and_start(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        [diagnostic] = collect(
            SymbolExtractionResult(files=(), failures=()),
            graph=GraphBuildResult(
                graph=CodeGraph(),
                diagnostics=(
                    GraphDiagnostic(
                        GraphDiagnosticKind.ORPHAN_NODE,
                        payment.id,
                        payment.path,
                        symbol=payment,
                    ),
                ),
            ),
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        symbol = thawed["symbol"]
        assert type(symbol) is dict
        assert type(symbol["decorators"]) is list
        assert symbol["decorators"] == ["dataclass"]
        assert type(symbol["start"]) is dict
        assert type(symbol["end"]) is dict
        assert symbol["start"] == {
            "line": payment.start.line,
            "column": payment.start.column,
        }

    def test_relationship_context_thaws_start_and_metadata(self) -> None:
        call = next(item for item in RELATIONSHIPS.relationships if item.metadata)
        [diagnostic] = collect(
            SymbolExtractionResult(files=(), failures=()),
            graph=GraphBuildResult(
                graph=CodeGraph(),
                diagnostics=(
                    GraphDiagnostic(
                        GraphDiagnosticKind.DUPLICATE_EDGE,
                        call.id,
                        call.path,
                        relationship=call,
                    ),
                ),
            ),
        )

        thawed = json_from_frozen(diagnostic.context)

        assert type(thawed) is dict
        relationship = thawed["relationship"]
        assert type(relationship) is dict
        assert type(relationship["start"]) is dict
        assert type(relationship["end"]) is dict
        assert type(relationship["metadata"]) is dict
        assert relationship["metadata"] == dict(call.metadata)
        relationship["metadata"]["reason"] = "changed"
        assert relationship["metadata"]["reason"] == "changed"


class TestContextImmutability:
    def test_nested_context_cannot_be_mutated(self) -> None:
        payment = symbol_named(SYMBOLS, "api.payments.Payment")
        original = {
            "symbol": symbol_to_json(payment),
            "notes": [{"kind": "orphan"}],
        }
        diagnostic = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code=GraphDiagnosticKind.ORPHAN_NODE.value,
            path=payment.path,
            context=original,
        )
        original["notes"][0]["kind"] = "changed"
        original["symbol"]["name"] = "Changed"

        assert isinstance(diagnostic.context, MappingProxyType)
        with pytest.raises(TypeError):
            diagnostic.context["extra"] = "no"
        symbol = diagnostic.context["symbol"]
        assert isinstance(symbol, Mapping)
        with pytest.raises(TypeError):
            symbol["name"] = "Changed"
        notes = diagnostic.context["notes"]
        assert notes == ({"kind": "orphan"},)
        assert isinstance(notes, tuple)
        nested = notes[0]
        assert isinstance(nested, Mapping)
        with pytest.raises(TypeError):
            nested["kind"] = "changed"
        assert json_from_frozen(diagnostic.context)["symbol"]["name"] == payment.name
        start = symbol["start"]
        assert isinstance(start, Mapping)
        with pytest.raises(TypeError):
            start["line"] = 99

    def test_collected_graph_context_is_recursively_frozen(self) -> None:
        call = next(item for item in RELATIONSHIPS.relationships if item.metadata)
        [diagnostic] = collect(
            SymbolExtractionResult(files=(), failures=()),
            graph=GraphBuildResult(
                graph=CodeGraph(),
                diagnostics=(
                    GraphDiagnostic(
                        GraphDiagnosticKind.DUPLICATE_EDGE,
                        call.id,
                        call.path,
                        relationship=call,
                    ),
                ),
            ),
        )
        relationship = diagnostic.context["relationship"]
        assert isinstance(relationship, Mapping)
        metadata = relationship["metadata"]
        assert isinstance(metadata, Mapping)
        with pytest.raises(TypeError):
            metadata["reason"] = "changed"
        start = relationship["start"]
        assert isinstance(start, Mapping)
        with pytest.raises(TypeError):
            start["column"] = 99
        assert json_from_frozen(diagnostic.context) == {
            "relationship": relationship_to_json(call)
        }


def test_stage_diagnostic_is_frozen() -> None:
    diagnostic = StageDiagnostic(
        stage=DiagnosticStage.SYMBOL_EXTRACTION,
        code=SYMBOL_EXTRACTION_FAILURE,
        path="app.py",
    )

    with pytest.raises(dataclasses.FrozenInstanceError):
        diagnostic.path = "other.py"
