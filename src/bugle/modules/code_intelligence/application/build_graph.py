import dataclasses
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum

from bugle.modules.code_intelligence.application.references import (
    RelationshipExtractionResult,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    CodeRelationship,
    GraphEdge,
    GraphNode,
    Symbol,
    edge_violation,
)


class GraphDiagnosticKind(StrEnum):
    DUPLICATE_NODE = "duplicate_node"
    """An identical symbol appeared more than once; one node was kept."""
    CONFLICTING_NODE = "conflicting_node"
    """A different symbol reused an existing ID and was rejected."""
    ORPHAN_NODE = "orphan_node"
    """A node's parent symbol is absent; the node was kept."""
    DUPLICATE_EDGE = "duplicate_edge"
    CONFLICTING_EDGE = "conflicting_edge"
    INCONSISTENT_RESOLUTION = "inconsistent_resolution"
    MISSING_SOURCE_NODE = "missing_source_node"
    MISSING_TARGET_NODE = "missing_target_node"
    CONTAINMENT_MISMATCH = "containment_mismatch"


@dataclass(frozen=True, slots=True)
class GraphDiagnostic:
    """A problem found while building the graph, carrying the affected data so
    nothing is discarded silently."""

    kind: GraphDiagnosticKind
    subject_id: str
    path: str
    symbol: Symbol | None = None
    relationship: CodeRelationship | None = None


@dataclass(frozen=True, slots=True)
class GraphBuildResult:
    graph: CodeGraph
    diagnostics: tuple[GraphDiagnostic, ...]


class GraphBuilder:
    """Builds a validated code graph from extracted symbols and relationships.

    Node and edge IDs are the symbol and relationship IDs. Items sharing an ID
    collapse to one; when they differ, the one with the lowest canonical form
    is kept so the result never depends on input order.
    """

    def build(
        self,
        symbols: SymbolExtractionResult,
        relationships: RelationshipExtractionResult,
    ) -> GraphBuildResult:
        diagnostics: list[GraphDiagnostic] = []
        all_symbols = (symbol for file in symbols.files for symbol in file.symbols)
        unique_symbols = _deduplicate(
            all_symbols, order=_symbol_order, diagnostics=diagnostics
        )
        nodes = {symbol.id: GraphNode(symbol) for symbol in unique_symbols}
        diagnostics.extend(_orphans(nodes))
        unique_relationships = _deduplicate(
            relationships.relationships,
            order=_relationship_order,
            diagnostics=diagnostics,
        )
        edges = _valid_edges(unique_relationships, nodes, diagnostics)
        diagnostics.sort(
            key=lambda d: (d.kind, d.path, d.subject_id, _diagnostic_order(d))
        )
        return GraphBuildResult(
            graph=CodeGraph(nodes.values(), edges), diagnostics=tuple(diagnostics)
        )


def _deduplicate[T: (Symbol, CodeRelationship)](
    items: Iterable[T],
    *,
    order: Callable[[T], str],
    diagnostics: list[GraphDiagnostic],
) -> list[T]:
    by_id: defaultdict[str, list[T]] = defaultdict(list)
    for item in items:
        by_id[item.id].append(item)
    unique: list[T] = []
    for item_id in sorted(by_id):
        kept, *others = sorted(by_id[item_id], key=order)
        unique.append(kept)
        diagnostics.extend(
            _duplicate(other, conflicting=other != kept) for other in others
        )
    return unique


def _duplicate(
    item: Symbol | CodeRelationship, *, conflicting: bool
) -> GraphDiagnostic:
    if isinstance(item, Symbol):
        kind = (
            GraphDiagnosticKind.CONFLICTING_NODE
            if conflicting
            else GraphDiagnosticKind.DUPLICATE_NODE
        )
        return GraphDiagnostic(kind, item.id, item.path, symbol=item)
    kind = (
        GraphDiagnosticKind.CONFLICTING_EDGE
        if conflicting
        else GraphDiagnosticKind.DUPLICATE_EDGE
    )
    return GraphDiagnostic(kind, item.id, item.path, relationship=item)


def _orphans(nodes: dict[str, GraphNode]) -> list[GraphDiagnostic]:
    return [
        GraphDiagnostic(
            GraphDiagnosticKind.ORPHAN_NODE, node.id, node.path, symbol=node.symbol
        )
        for node in nodes.values()
        if node.symbol.parent_id is not None and node.symbol.parent_id not in nodes
    ]


def _valid_edges(
    relationships: Iterable[CodeRelationship],
    nodes: dict[str, GraphNode],
    diagnostics: list[GraphDiagnostic],
) -> list[GraphEdge]:
    edges: list[GraphEdge] = []
    for relationship in relationships:
        edge = GraphEdge(relationship)
        violation = edge_violation(edge, nodes)
        if violation is None:
            edges.append(edge)
            continue
        diagnostics.append(
            GraphDiagnostic(
                GraphDiagnosticKind(violation.value),
                relationship.id,
                relationship.path,
                relationship=relationship,
            )
        )
    return edges


def _symbol_order(symbol: Symbol) -> str:
    return repr(dataclasses.astuple(symbol))


def _relationship_order(relationship: CodeRelationship) -> str:
    start, end = relationship.start, relationship.end
    return repr(
        (
            relationship.type.value,
            relationship.source_id,
            relationship.target_id,
            relationship.path,
            (start.line, start.column, end.line, end.column),
            relationship.status.value,
            sorted(relationship.metadata.items()),
        )
    )


def _diagnostic_order(diagnostic: GraphDiagnostic) -> str:
    if diagnostic.symbol is not None:
        return _symbol_order(diagnostic.symbol)
    if diagnostic.relationship is not None:
        return _relationship_order(diagnostic.relationship)
    return ""
