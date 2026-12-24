import random

import pytest

from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    CodeRelationship,
    EdgeDirection,
    GraphEdge,
    GraphInvariantError,
    GraphNode,
    Language,
    RelationshipType,
    ResolutionStatus,
    SourcePosition,
    Symbol,
    SymbolKind,
    relationship_id,
    symbol_id,
)


def make_symbol(
    name: str,
    kind: SymbolKind = SymbolKind.FUNCTION,
    *,
    parent: Symbol | None = None,
    path: str = "app.py",
    line: int = 0,
    end_line: int | None = None,
    language: Language = Language.PYTHON,
) -> Symbol:
    qualified_name = f"{parent.qualified_name}.{name}" if parent else name
    return Symbol(
        id=symbol_id(path, kind, qualified_name, 0),
        name=name,
        kind=kind,
        language=language,
        path=path,
        qualified_name=qualified_name,
        start=SourcePosition(line, 0),
        end=SourcePosition(line + 1 if end_line is None else end_line, 0),
        parent_id=parent.id if parent else None,
    )


def make_relationship(
    relationship_type: RelationshipType,
    source: Symbol,
    target: Symbol | None,
    *,
    status: ResolutionStatus | None = None,
    line: int = 0,
    key: str | None = None,
) -> CodeRelationship:
    if status is None:
        status = ResolutionStatus.RESOLVED if target else ResolutionStatus.UNRESOLVED
    return CodeRelationship(
        id=relationship_id(
            relationship_type, source.id, key or (target.id if target else "?"), 0
        ),
        type=relationship_type,
        source_id=source.id,
        target_id=target.id if target else None,
        path=source.path,
        start=SourcePosition(line, 4),
        end=SourcePosition(line, 12),
        status=status,
    )


MODULE = make_symbol("app", SymbolKind.MODULE, end_line=20)
SERVICE = make_symbol("Service", SymbolKind.CLASS, parent=MODULE, line=1, end_line=8)
RUN = make_symbol("run", SymbolKind.METHOD, parent=SERVICE, line=2)
SAVE = make_symbol("save", SymbolKind.METHOD, parent=SERVICE, line=5)
HELPER = make_symbol("helper", parent=MODULE, line=10)
WEB = make_symbol(
    "web/ui", SymbolKind.MODULE, path="web/ui.ts", language=Language.TYPESCRIPT
)
SYMBOLS = (MODULE, SERVICE, RUN, SAVE, HELPER, WEB)

CONTAINS = [
    make_relationship(RelationshipType.CONTAINS, s, c, line=c.start.line)
    for s, c in ((MODULE, SERVICE), (SERVICE, RUN), (SERVICE, SAVE), (MODULE, HELPER))
]
RUN_CALLS_SAVE = make_relationship(RelationshipType.CALLS, RUN, SAVE, line=3)
RUN_CALLS_HELPER = make_relationship(RelationshipType.CALLS, RUN, HELPER, line=4)
RUN_CALLS_UNKNOWN = make_relationship(
    RelationshipType.CALLS, RUN, None, line=4, key="print"
)
WEB_IMPORTS_APP = make_relationship(
    RelationshipType.IMPORTS, WEB, MODULE, status=ResolutionStatus.PARTIALLY_RESOLVED
)
RELATIONSHIPS = (
    *CONTAINS,
    RUN_CALLS_SAVE,
    RUN_CALLS_HELPER,
    RUN_CALLS_UNKNOWN,
    WEB_IMPORTS_APP,
)


def build(
    symbols: tuple[Symbol, ...] = SYMBOLS,
    relationships: tuple[CodeRelationship, ...] = RELATIONSHIPS,
) -> CodeGraph:
    return CodeGraph(
        (GraphNode(s) for s in symbols), (GraphEdge(r) for r in relationships)
    )


def ids(items: tuple[GraphNode, ...] | tuple[GraphEdge, ...]) -> list[str]:
    return [item.id for item in items]


class TestNodesAndEdges:
    def test_nodes_expose_their_symbols_identity_and_location(self) -> None:
        node = GraphNode(RUN)

        assert (node.id, node.name, node.kind, node.language) == (
            RUN.id,
            "run",
            SymbolKind.METHOD,
            Language.PYTHON,
        )
        assert (node.path, node.qualified_name) == ("app.py", "app.Service.run")
        assert (node.start, node.end) == (RUN.start, RUN.end)

    def test_edges_preserve_relationship_semantics(self) -> None:
        edge = GraphEdge(WEB_IMPORTS_APP)

        assert (edge.id, edge.source_id, edge.target_id) == (
            WEB_IMPORTS_APP.id,
            WEB.id,
            MODULE.id,
        )
        assert edge.type is RelationshipType.IMPORTS
        assert edge.status is ResolutionStatus.PARTIALLY_RESOLVED
        assert edge.metadata == WEB_IMPORTS_APP.metadata

    def test_unresolved_edges_are_kept_without_inventing_targets(self) -> None:
        graph = build()

        unresolved = graph.edge(RUN_CALLS_UNKNOWN.id)
        assert unresolved is not None
        assert unresolved.target_id is None
        assert len(graph.nodes) == len(SYMBOLS)
        assert RUN_CALLS_UNKNOWN.id in ids(graph.outgoing(RUN.id))


class TestInvariants:
    def test_duplicate_node_ids_are_rejected(self) -> None:
        with pytest.raises(GraphInvariantError, match="Duplicate node"):
            build(symbols=(*SYMBOLS, RUN))

    def test_duplicate_edge_ids_are_rejected(self) -> None:
        with pytest.raises(GraphInvariantError, match="Duplicate edge"):
            build(relationships=(*RELATIONSHIPS, RUN_CALLS_SAVE))

    @pytest.mark.parametrize(
        ("relationship", "violation"),
        [
            (
                make_relationship(RelationshipType.CALLS, make_symbol("ghost"), HELPER),
                "missing_source_node",
            ),
            (
                make_relationship(RelationshipType.CALLS, RUN, make_symbol("ghost")),
                "missing_target_node",
            ),
            (
                make_relationship(
                    RelationshipType.CALLS,
                    RUN,
                    SAVE,
                    status=ResolutionStatus.UNRESOLVED,
                    key="inconsistent",
                ),
                "inconsistent_resolution",
            ),
            (
                make_relationship(
                    RelationshipType.CALLS, RUN, None, status=ResolutionStatus.RESOLVED
                ),
                "inconsistent_resolution",
            ),
            (
                make_relationship(RelationshipType.CONTAINS, MODULE, RUN),
                "containment_mismatch",
            ),
        ],
    )
    def test_invalid_edges_are_rejected(
        self, relationship: CodeRelationship, violation: str
    ) -> None:
        with pytest.raises(GraphInvariantError, match=violation):
            build(relationships=(*RELATIONSHIPS, relationship))


class TestQueries:
    def test_node_lookup(self) -> None:
        graph = build()

        assert graph.node(SAVE.id) == GraphNode(SAVE)
        assert graph.node("missing") is None

    def test_outgoing_and_incoming_edges(self) -> None:
        graph = build()

        assert ids(graph.outgoing(RUN.id)) == [
            RUN_CALLS_SAVE.id,
            RUN_CALLS_HELPER.id,
            RUN_CALLS_UNKNOWN.id,
        ]
        assert ids(graph.incoming(SAVE.id)) == [RUN_CALLS_SAVE.id, CONTAINS[2].id]
        assert ids(graph.incoming(SAVE.id, RelationshipType.CALLS)) == [
            RUN_CALLS_SAVE.id
        ]
        assert graph.outgoing(SAVE.id) == ()
        assert graph.incoming("missing") == ()

    def test_neighbours_follow_resolved_edges_by_direction(self) -> None:
        graph = build()

        assert ids(graph.neighbours(RUN.id)) == [SERVICE.id, SAVE.id, HELPER.id]
        assert ids(graph.neighbours(RUN.id, EdgeDirection.OUTGOING)) == [
            SAVE.id,
            HELPER.id,
        ]
        assert ids(graph.neighbours(RUN.id, EdgeDirection.INCOMING)) == [SERVICE.id]
        assert ids(
            graph.neighbours(MODULE.id, relationship_type=RelationshipType.IMPORTS)
        ) == [WEB.id]

    def test_filters(self) -> None:
        graph = build()

        assert ids(graph.nodes_of_kind(SymbolKind.METHOD)) == [RUN.id, SAVE.id]
        assert ids(graph.nodes_in_file("web/ui.ts")) == [WEB.id]
        assert ids(graph.edges_of_type(RelationshipType.IMPORTS)) == [
            WEB_IMPORTS_APP.id
        ]
        assert graph.nodes_in_file("absent.py") == ()


class TestStatisticsAndOrdering:
    def test_statistics_are_derived_from_the_graph(self) -> None:
        statistics = build().statistics

        assert (statistics.total_nodes, statistics.total_edges) == (6, 8)
        assert dict(statistics.nodes_by_kind) == {
            SymbolKind.CLASS: 1,
            SymbolKind.FUNCTION: 1,
            SymbolKind.METHOD: 2,
            SymbolKind.MODULE: 2,
        }
        assert dict(statistics.nodes_by_language) == {
            Language.PYTHON: 5,
            Language.TYPESCRIPT: 1,
        }
        assert dict(statistics.nodes_by_file) == {"app.py": 5, "web/ui.ts": 1}
        assert dict(statistics.edges_by_type) == {
            RelationshipType.CALLS: 3,
            RelationshipType.CONTAINS: 4,
            RelationshipType.IMPORTS: 1,
        }
        assert (
            statistics.resolved_edges,
            statistics.partially_resolved_edges,
            statistics.unresolved_edges,
        ) == (6, 1, 1)

    def test_empty_graph(self) -> None:
        graph = CodeGraph()

        assert graph.nodes == graph.edges == ()
        assert graph.statistics.total_nodes == graph.statistics.total_edges == 0
        assert dict(graph.statistics.nodes_by_kind) == {}

    def test_order_does_not_depend_on_input_order(self) -> None:
        shuffled_symbols = list(SYMBOLS)
        shuffled_relationships = list(RELATIONSHIPS)
        random.Random(7).shuffle(shuffled_symbols)
        random.Random(7).shuffle(shuffled_relationships)

        graph = build(tuple(shuffled_symbols), tuple(shuffled_relationships))

        assert graph == build()
        assert ids(graph.nodes) == [
            MODULE.id,
            SERVICE.id,
            RUN.id,
            SAVE.id,
            HELPER.id,
            WEB.id,
        ]
