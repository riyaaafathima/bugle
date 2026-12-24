from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from bugle.modules.code_intelligence.domain.languages import Language
from bugle.modules.code_intelligence.domain.relationships import (
    CodeRelationship,
    RelationshipType,
    ResolutionStatus,
)
from bugle.modules.code_intelligence.domain.source import SourcePosition
from bugle.modules.code_intelligence.domain.symbols import Symbol, SymbolKind


class GraphInvariantError(ValueError):
    """Raised when a graph would contain inconsistent nodes or edges."""


class EdgeDirection(StrEnum):
    OUTGOING = "outgoing"
    INCOMING = "incoming"
    BOTH = "both"


class EdgeViolation(StrEnum):
    INCONSISTENT_RESOLUTION = "inconsistent_resolution"
    """An unresolved edge has a target, or a (partially) resolved one has none."""
    MISSING_SOURCE_NODE = "missing_source_node"
    MISSING_TARGET_NODE = "missing_target_node"
    CONTAINMENT_MISMATCH = "containment_mismatch"
    """A containment edge disagrees with the contained symbol's parent."""


@dataclass(frozen=True, slots=True)
class GraphNode:
    """A code entity; its identity and location are those of its symbol."""

    symbol: Symbol

    @property
    def id(self) -> str:
        return self.symbol.id

    @property
    def name(self) -> str:
        return self.symbol.name

    @property
    def kind(self) -> SymbolKind:
        return self.symbol.kind

    @property
    def language(self) -> Language:
        return self.symbol.language

    @property
    def path(self) -> str:
        return self.symbol.path

    @property
    def qualified_name(self) -> str:
        return self.symbol.qualified_name

    @property
    def start(self) -> SourcePosition:
        return self.symbol.start

    @property
    def end(self) -> SourcePosition:
        return self.symbol.end


@dataclass(frozen=True, slots=True)
class GraphEdge:
    """A relationship between nodes. Unresolved edges keep ``target_id`` None
    rather than pointing at an invented node."""

    relationship: CodeRelationship

    @property
    def id(self) -> str:
        return self.relationship.id

    @property
    def source_id(self) -> str:
        return self.relationship.source_id

    @property
    def target_id(self) -> str | None:
        return self.relationship.target_id

    @property
    def type(self) -> RelationshipType:
        return self.relationship.type

    @property
    def status(self) -> ResolutionStatus:
        return self.relationship.status

    @property
    def metadata(self) -> Mapping[str, str]:
        return self.relationship.metadata


def edge_violation(
    edge: GraphEdge, nodes: Mapping[str, GraphNode]
) -> EdgeViolation | None:
    """The first invariant ``edge`` breaks against ``nodes``, if any."""
    if (edge.target_id is None) != (edge.status is ResolutionStatus.UNRESOLVED):
        return EdgeViolation.INCONSISTENT_RESOLUTION
    if edge.source_id not in nodes:
        return EdgeViolation.MISSING_SOURCE_NODE
    if edge.target_id is None:
        return None
    target = nodes.get(edge.target_id)
    if target is None:
        return EdgeViolation.MISSING_TARGET_NODE
    if (
        edge.type is RelationshipType.CONTAINS
        and target.symbol.parent_id != edge.source_id
    ):
        return EdgeViolation.CONTAINMENT_MISMATCH
    return None


@dataclass(frozen=True, slots=True)
class GraphStatistics:
    total_nodes: int
    total_edges: int
    nodes_by_kind: Mapping[SymbolKind, int]
    nodes_by_language: Mapping[Language, int]
    nodes_by_file: Mapping[str, int]
    edges_by_type: Mapping[RelationshipType, int]
    resolved_edges: int
    partially_resolved_edges: int
    unresolved_edges: int


class CodeGraph:
    """An immutable, in-memory code graph with lookup operations.

    Nodes are ordered by file and source position (enclosing symbols first),
    edges by file, position, type and ID, so equal inputs give equal graphs
    regardless of input order.
    """

    def __init__(
        self, nodes: Iterable[GraphNode] = (), edges: Iterable[GraphEdge] = ()
    ) -> None:
        self._nodes = tuple(sorted(nodes, key=_node_order))
        self._edges = tuple(sorted(edges, key=_edge_order))
        self._nodes_by_id = _unique_by_id(self._nodes, "node")
        self._edges_by_id = _unique_by_id(self._edges, "edge")
        self._outgoing: defaultdict[str, list[GraphEdge]] = defaultdict(list)
        self._incoming: defaultdict[str, list[GraphEdge]] = defaultdict(list)
        for edge in self._edges:
            violation = edge_violation(edge, self._nodes_by_id)
            if violation is not None:
                raise GraphInvariantError(f"Edge {edge.id} is invalid: {violation}.")
            self._outgoing[edge.source_id].append(edge)
            if edge.target_id is not None:
                self._incoming[edge.target_id].append(edge)
        self._statistics = _statistics(self._nodes, self._edges)

    @property
    def nodes(self) -> tuple[GraphNode, ...]:
        return self._nodes

    @property
    def edges(self) -> tuple[GraphEdge, ...]:
        return self._edges

    @property
    def statistics(self) -> GraphStatistics:
        return self._statistics

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, CodeGraph):
            return NotImplemented
        return self._nodes == other._nodes and self._edges == other._edges

    def node(self, node_id: str) -> GraphNode | None:
        return self._nodes_by_id.get(node_id)

    def edge(self, edge_id: str) -> GraphEdge | None:
        return self._edges_by_id.get(edge_id)

    def outgoing(
        self, node_id: str, relationship_type: RelationshipType | None = None
    ) -> tuple[GraphEdge, ...]:
        """Edges from ``node_id``, including unresolved ones."""
        return _of_type(self._outgoing.get(node_id, ()), relationship_type)

    def incoming(
        self, node_id: str, relationship_type: RelationshipType | None = None
    ) -> tuple[GraphEdge, ...]:
        return _of_type(self._incoming.get(node_id, ()), relationship_type)

    def neighbours(
        self,
        node_id: str,
        direction: EdgeDirection = EdgeDirection.BOTH,
        relationship_type: RelationshipType | None = None,
    ) -> tuple[GraphNode, ...]:
        """Nodes joined to ``node_id`` by resolved edges, in graph order."""
        neighbour_ids: set[str] = set()
        if direction is not EdgeDirection.INCOMING:
            neighbour_ids.update(
                edge.target_id
                for edge in self.outgoing(node_id, relationship_type)
                if edge.target_id is not None
            )
        if direction is not EdgeDirection.OUTGOING:
            neighbour_ids.update(
                edge.source_id for edge in self.incoming(node_id, relationship_type)
            )
        return tuple(node for node in self._nodes if node.id in neighbour_ids)

    def nodes_of_kind(self, kind: SymbolKind) -> tuple[GraphNode, ...]:
        return tuple(node for node in self._nodes if node.kind is kind)

    def nodes_in_file(self, path: str) -> tuple[GraphNode, ...]:
        return tuple(node for node in self._nodes if node.path == path)

    def edges_of_type(
        self, relationship_type: RelationshipType
    ) -> tuple[GraphEdge, ...]:
        return _of_type(self._edges, relationship_type)


def _node_order(node: GraphNode) -> tuple[str, int, int, int, int, str]:
    start, end = node.start, node.end
    return (node.path, start.line, start.column, -end.line, -end.column, node.id)


def _edge_order(edge: GraphEdge) -> tuple[str, int, int, str, str]:
    relationship = edge.relationship
    start = relationship.start
    return (relationship.path, start.line, start.column, edge.type, edge.id)


def _unique_by_id[T: (GraphNode, GraphEdge)](
    items: tuple[T, ...], label: str
) -> dict[str, T]:
    by_id: dict[str, T] = {}
    for item in items:
        if item.id in by_id:
            raise GraphInvariantError(f"Duplicate {label} ID {item.id}.")
        by_id[item.id] = item
    return by_id


def _of_type(
    edges: Iterable[GraphEdge], relationship_type: RelationshipType | None
) -> tuple[GraphEdge, ...]:
    return tuple(
        edge
        for edge in edges
        if relationship_type is None or edge.type is relationship_type
    )


def _counts[K: str](values: Iterable[K]) -> Mapping[K, int]:
    counts = Counter(values)
    return MappingProxyType({key: counts[key] for key in sorted(counts)})


def _statistics(
    nodes: tuple[GraphNode, ...], edges: tuple[GraphEdge, ...]
) -> GraphStatistics:
    statuses = Counter(edge.status for edge in edges)
    return GraphStatistics(
        total_nodes=len(nodes),
        total_edges=len(edges),
        nodes_by_kind=_counts(node.kind for node in nodes),
        nodes_by_language=_counts(node.language for node in nodes),
        nodes_by_file=_counts(node.path for node in nodes),
        edges_by_type=_counts(edge.type for edge in edges),
        resolved_edges=statuses[ResolutionStatus.RESOLVED],
        partially_resolved_edges=statuses[ResolutionStatus.PARTIALLY_RESOLVED],
        unresolved_edges=statuses[ResolutionStatus.UNRESOLVED],
    )
