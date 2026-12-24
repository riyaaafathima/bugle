import dataclasses
from collections import Counter
from collections.abc import Mapping

import pytest
from source_fixtures import JAVASCRIPT_SOURCE, PYTHON_WITH_ERRORS, TYPESCRIPT_SOURCE

from bugle.modules.code_intelligence.application import (
    ExtractRelationships,
    ExtractSymbols,
    FileSymbols,
    GraphBuilder,
    GraphBuildResult,
    GraphDiagnosticKind,
    ParseResult,
    RelationshipExtractionResult,
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    DiscoveredFile,
    Language,
    RelationshipType,
    ResolutionStatus,
    SymbolKind,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)

REPOSITORY = {
    "shop/__init__.py": "",
    "shop/models.py": (
        "class Order:\n"
        "    def total(self):\n"
        "        return self.subtotal()\n"
        "\n"
        "    def subtotal(self):\n"
        "        return 0\n"
    ),
    "shop/service.py": (
        "from shop.models import Order, Missing\n"
        "import requests\n"
        "\n"
        "def checkout():\n"
        "    order = Order()\n"
        "    requests.post(order.total())\n"
    ),
    "shop/broken.py": PYTHON_WITH_ERRORS,
    "web/cart.js": JAVASCRIPT_SOURCE,
    "web/format.js": "export function format(value) { return value; }\n",
    "web/repository.ts": TYPESCRIPT_SOURCE,
}


def extract(
    files: Mapping[str, str],
) -> tuple[SymbolExtractionResult, RelationshipExtractionResult]:
    parser = TreeSitterParser()
    parsed = tuple(
        parser.parse(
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
    parse_result = ParseResult(parsed=parsed, failures=())
    symbols = ExtractSymbols(default_symbol_extractors()).extract(parse_result)
    relationships = ExtractRelationships(default_reference_extractors()).extract(
        parse_result, symbols
    )
    return symbols, relationships


SYMBOLS, RELATIONSHIPS = extract(REPOSITORY)


def build(
    symbols: SymbolExtractionResult = SYMBOLS,
    relationships: RelationshipExtractionResult = RELATIONSHIPS,
) -> GraphBuildResult:
    return GraphBuilder().build(symbols, relationships)


def with_files(*files: FileSymbols) -> SymbolExtractionResult:
    return SymbolExtractionResult(files=files, failures=())


def with_relationships(
    *relationships: CodeRelationship,
) -> RelationshipExtractionResult:
    return RelationshipExtractionResult(relationships=relationships, diagnostics=())


def node_id(qualified_name: str) -> str:
    return next(
        s.id
        for file in SYMBOLS.files
        for s in file.symbols
        if s.qualified_name == qualified_name
    )


class TestGraphFromRealExtraction:
    def test_every_symbol_becomes_a_node_with_its_original_location(self) -> None:
        result = build()

        symbols = [s for file in SYMBOLS.files for s in file.symbols]
        assert result.diagnostics == ()
        assert len(result.graph.nodes) == len(symbols)
        for symbol in symbols:
            node = result.graph.node(symbol.id)
            assert node is not None
            assert node.symbol == symbol
            assert (node.start, node.end, node.path) == (
                symbol.start,
                symbol.end,
                symbol.path,
            )

    def test_every_relationship_becomes_an_edge_with_its_id_and_semantics(self) -> None:
        graph = build().graph

        assert len(graph.edges) == len(RELATIONSHIPS.relationships)
        for relationship in RELATIONSHIPS.relationships:
            edge = graph.edge(relationship.id)
            assert edge is not None
            assert edge.relationship == relationship

    def test_containment_call_and_import_edges(self) -> None:
        graph = build().graph
        order = node_id("shop.models.Order")
        total = node_id("shop.models.Order.total")
        subtotal = node_id("shop.models.Order.subtotal")
        checkout = node_id("shop.service.checkout")

        assert [
            n.name
            for n in graph.neighbours(
                order, relationship_type=RelationshipType.CONTAINS
            )
        ] == [
            "shop.models",
            "total",
            "subtotal",
        ]
        [self_call] = graph.outgoing(total, RelationshipType.CALLS)
        assert (self_call.target_id, self_call.status) == (
            subtotal,
            ResolutionStatus.RESOLVED,
        )
        callers_of_order = [
            e.source_id
            for e in graph.incoming(order)
            if e.type is not RelationshipType.CONTAINS
        ]
        assert callers_of_order == [node_id("shop.service"), checkout]

        imports = {
            e.metadata["local_name"]: (e.status, e.target_id)
            for e in graph.outgoing(node_id("shop.service"), RelationshipType.IMPORTS)
        }
        assert imports == {
            "Order": (ResolutionStatus.RESOLVED, order),
            "Missing": (ResolutionStatus.PARTIALLY_RESOLVED, node_id("shop.models")),
            "requests": (ResolutionStatus.UNRESOLVED, None),
        }

    def test_unresolved_relationships_are_preserved_without_fake_nodes(self) -> None:
        graph = build().graph

        unresolved = [e for e in graph.edges if e.status is ResolutionStatus.UNRESOLVED]
        assert unresolved
        assert all(e.target_id is None for e in unresolved)
        post = next(
            e for e in unresolved if e.metadata.get("callee") == "requests.post"
        )
        assert post.metadata["reason"] == "external_module"
        node_ids = {n.id for n in graph.nodes}
        symbol_ids = {s.id for file in SYMBOLS.files for s in file.symbols}
        assert node_ids == symbol_ids

    def test_statistics_match_the_extracted_data(self) -> None:
        statistics = build().graph.statistics
        symbols = [s for file in SYMBOLS.files for s in file.symbols]
        relationships = RELATIONSHIPS.relationships

        assert statistics.total_nodes == len(symbols)
        assert statistics.total_edges == len(relationships)
        assert dict(statistics.nodes_by_language) == {
            Language.JAVASCRIPT: sum(
                1 for s in symbols if s.language is Language.JAVASCRIPT
            ),
            Language.PYTHON: sum(1 for s in symbols if s.language is Language.PYTHON),
            Language.TYPESCRIPT: sum(
                1 for s in symbols if s.language is Language.TYPESCRIPT
            ),
        }
        assert dict(statistics.nodes_by_file) == dict(
            sorted(Counter(s.path for s in symbols).items())
        )
        assert dict(statistics.edges_by_type) == dict(
            sorted(Counter(r.type for r in relationships).items())
        )
        statuses = Counter(r.status for r in relationships)
        assert (
            statistics.resolved_edges,
            statistics.partially_resolved_edges,
            statistics.unresolved_edges,
        ) == (
            statuses[ResolutionStatus.RESOLVED],
            statuses[ResolutionStatus.PARTIALLY_RESOLVED],
            statuses[ResolutionStatus.UNRESOLVED],
        )
        assert statistics.unresolved_edges > 0
        assert statistics.nodes_by_kind[SymbolKind.INTERFACE] == 1

    def test_filters_across_files_and_languages(self) -> None:
        graph = build().graph

        assert [n.qualified_name for n in graph.nodes_of_kind(SymbolKind.MODULE)] == [
            "shop",
            "shop.broken",
            "shop.models",
            "shop.service",
            "web/cart",
            "web/format",
            "web/repository",
        ]
        assert [n.name for n in graph.nodes_in_file("web/repository.ts")] == [
            "web/repository",
            "Repository",
            "MemoryRepository",
            "find",
        ]
        assert all(
            e.type is RelationshipType.IMPORTS
            for e in graph.edges_of_type(RelationshipType.IMPORTS)
        )

    def test_files_with_syntax_errors_contribute_their_recovered_symbols(self) -> None:
        graph = build().graph

        assert [n.name for n in graph.nodes_in_file("shop/broken.py")] == [
            "shop.broken",
            "broken",
            "still_parsed",
        ]

    def test_empty_repository(self) -> None:
        result = build(*extract({}))

        assert result.graph.nodes == result.graph.edges == ()
        assert result.diagnostics == ()
        assert result.graph.statistics.total_nodes == 0


class TestDeterminism:
    def test_identical_inputs_build_identical_graphs(self) -> None:
        assert build() == build()
        assert build(*extract(REPOSITORY)) == build()

    def test_input_order_does_not_matter(self) -> None:
        reversed_symbols = with_files(*reversed(SYMBOLS.files))
        reversed_relationships = with_relationships(
            *reversed(RELATIONSHIPS.relationships)
        )

        assert build(reversed_symbols, reversed_relationships) == build()

    def test_ids_are_the_stable_symbol_and_relationship_ids(self) -> None:
        graph = build().graph
        edited = dict(REPOSITORY)
        edited["shop/models.py"] = "import os\n\n\n" + REPOSITORY["shop/models.py"]
        edited_graph = build(*extract(edited)).graph

        assert {n.id for n in graph.nodes} == {
            s.id for file in SYMBOLS.files for s in file.symbols
        }
        assert {e.id for e in graph.edges} == {
            r.id for r in RELATIONSHIPS.relationships
        }
        unchanged = {n.id for n in graph.nodes_in_file("shop/models.py")}
        assert unchanged <= {n.id for n in edited_graph.nodes_in_file("shop/models.py")}
        calls = {e.id for e in graph.edges_of_type(RelationshipType.CALLS)}
        assert calls <= {
            e.id for e in edited_graph.edges_of_type(RelationshipType.CALLS)
        }


class TestValidationDiagnostics:
    def test_duplicate_symbols_collapse_to_one_node(self) -> None:
        models = next(f for f in SYMBOLS.files if f.path == "shop/models.py")

        result = build(with_files(*SYMBOLS.files, models))

        assert result.graph == build().graph
        kinds = Counter(d.kind for d in result.diagnostics)
        assert kinds == {GraphDiagnosticKind.DUPLICATE_NODE: len(models.symbols)}
        assert all(d.symbol in models.symbols for d in result.diagnostics)

    @pytest.mark.parametrize("conflict_first", [True, False])
    def test_conflicting_symbols_are_resolved_deterministically(
        self, conflict_first: bool
    ) -> None:
        models = next(f for f in SYMBOLS.files if f.path == "shop/models.py")
        total = next(s for s in models.symbols if s.name == "total")
        impostor = dataclasses.replace(total, name="zzz_total")
        conflicting = FileSymbols(models.path, models.language, (impostor,), ())
        files = (
            (conflicting, *SYMBOLS.files)
            if conflict_first
            else (*SYMBOLS.files, conflicting)
        )

        result = build(with_files(*files))

        assert result.graph.node(total.id) is not None
        assert result.graph.node(total.id).name == "total"
        [diagnostic] = result.diagnostics
        assert (diagnostic.kind, diagnostic.symbol) == (
            GraphDiagnosticKind.CONFLICTING_NODE,
            impostor,
        )

    def test_duplicate_and_conflicting_relationships(self) -> None:
        relationships = RELATIONSHIPS.relationships
        duplicate = relationships[0]
        conflicting = dataclasses.replace(relationships[1], start=relationships[1].end)

        for ordering in (1, -1):
            extra = (duplicate, conflicting)[::ordering]
            result = build(relationships=with_relationships(*relationships, *extra))

            assert result.graph == build().graph
            assert [(d.kind, d.relationship) for d in result.diagnostics] == [
                (GraphDiagnosticKind.CONFLICTING_EDGE, conflicting),
                (GraphDiagnosticKind.DUPLICATE_EDGE, duplicate),
            ]

    def test_relationships_to_missing_nodes_are_reported_not_dropped(self) -> None:
        models = next(f for f in SYMBOLS.files if f.path == "shop/models.py")
        removed = {s.id for s in models.symbols}
        relationships = RELATIONSHIPS.relationships

        result = build(with_files(*(f for f in SYMBOLS.files if f is not models)))

        def reported(kind: GraphDiagnosticKind) -> set[str]:
            return {d.subject_id for d in result.diagnostics if d.kind is kind}

        expected_missing_source = {
            r.id for r in relationships if r.source_id in removed
        }
        expected_missing_target = {
            r.id
            for r in relationships
            if r.target_id in removed and r.source_id not in removed
        }
        assert expected_missing_target
        assert (
            reported(GraphDiagnosticKind.MISSING_SOURCE_NODE) == expected_missing_source
        )
        assert (
            reported(GraphDiagnosticKind.MISSING_TARGET_NODE) == expected_missing_target
        )
        assert all(d.relationship is not None for d in result.diagnostics)
        assert len(result.graph.edges) + len(result.diagnostics) == len(relationships)

    def test_nodes_whose_parent_is_absent_are_kept_and_reported(self) -> None:
        models = next(f for f in SYMBOLS.files if f.path == "shop/models.py")
        headless = FileSymbols(models.path, models.language, models.symbols[1:], ())
        others = [f for f in SYMBOLS.files if f.path != models.path]
        relationships = [
            r
            for r in RELATIONSHIPS.relationships
            if models.symbols[0].id not in (r.source_id, r.target_id)
        ]

        result = build(
            with_files(headless, *others), with_relationships(*relationships)
        )

        orphans = [
            d for d in result.diagnostics if d.kind is GraphDiagnosticKind.ORPHAN_NODE
        ]
        assert [d.symbol.name for d in orphans] == ["Order"]
        assert result.graph.node(orphans[0].subject_id) is not None

    def test_inconsistent_resolution_is_reported(self) -> None:
        call = next(
            r
            for r in RELATIONSHIPS.relationships
            if r.type is RelationshipType.CALLS
            and r.status is ResolutionStatus.RESOLVED
        )
        broken = dataclasses.replace(call, status=ResolutionStatus.UNRESOLVED)
        others = [r for r in RELATIONSHIPS.relationships if r.id != call.id]

        result = build(relationships=with_relationships(*others, broken))

        assert [(d.kind, d.relationship) for d in result.diagnostics] == [
            (GraphDiagnosticKind.INCONSISTENT_RESOLUTION, broken)
        ]
        assert result.graph.edge(call.id) is None
