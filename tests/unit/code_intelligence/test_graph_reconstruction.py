from datetime import UTC, datetime
from uuid import uuid4

import pytest
from test_code_graph import (
    HELPER,
    MODULE,
    RELATIONSHIPS,
    RUN,
    RUN_CALLS_UNKNOWN,
    SAVE,
    SERVICE,
    SYMBOLS,
    WEB,
    WEB_IMPORTS_APP,
    build,
    make_relationship,
    make_symbol,
)

from bugle.modules.code_intelligence.application import (
    GRAPH_FORMAT_VERSION,
    CorruptCodeGraphError,
    UnsupportedGraphFormatError,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    GraphEdge,
    GraphInvariantError,
    GraphNode,
    Language,
    RelationshipType,
    ResolutionStatus,
    SymbolKind,
)
from bugle.modules.code_intelligence.infrastructure.graph_mappers import (
    edge_to_model,
    graph_header_to_model,
    node_to_model,
)
from bugle.modules.code_intelligence.infrastructure.graph_reconstruction import (
    reconstruct_code_graph,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
)

IMPORT = make_symbol("os", SymbolKind.IMPORT, parent=MODULE, line=12)
IMPORT_OS = make_relationship(RelationshipType.IMPORTS, MODULE, IMPORT, line=12)


def _persist(
    graph: CodeGraph, *, format_version: int = GRAPH_FORMAT_VERSION
) -> tuple[CodeGraphModel, list[CodeGraphNodeModel], list[CodeGraphEdgeModel]]:
    graph_id = uuid4()
    header = graph_header_to_model(
        graph_id=graph_id,
        analysis_job_id=uuid4(),
        format_version=format_version,
        node_count=len(graph.nodes),
        edge_count=len(graph.edges),
        diagnostic_count=0,
        created_at=datetime.now(UTC),
    )
    nodes = [node_to_model(graph_id, node) for node in graph.nodes]
    edges = [edge_to_model(graph_id, edge) for edge in graph.edges]
    return header, nodes, edges


def _full_graph() -> CodeGraph:
    return CodeGraph(
        [GraphNode(symbol) for symbol in (*SYMBOLS, IMPORT)],
        [GraphEdge(relationship) for relationship in (*RELATIONSHIPS, IMPORT_OS)],
    )


class TestSuccessfulReconstruction:
    def test_empty_graph(self) -> None:
        graph = CodeGraph()

        reconstructed = reconstruct_code_graph(*_persist(graph))

        assert reconstructed == graph
        assert reconstructed.nodes == ()
        assert reconstructed.edges == ()

    def test_graph_with_nodes_and_edges(self) -> None:
        graph = build()

        reconstructed = reconstruct_code_graph(*_persist(graph))

        assert reconstructed == graph
        assert reconstructed.node(SAVE.id) == GraphNode(SAVE)

    def test_unresolved_relationships_keep_a_null_target(self) -> None:
        graph = build()

        reconstructed = reconstruct_code_graph(*_persist(graph))

        unresolved = reconstructed.edge(RUN_CALLS_UNKNOWN.id)
        assert unresolved is not None
        assert unresolved.target_id is None
        assert unresolved.status is ResolutionStatus.UNRESOLVED

    def test_partial_imports_keep_the_module_target(self) -> None:
        graph = build()

        reconstructed = reconstruct_code_graph(*_persist(graph))

        partial = reconstructed.edge(WEB_IMPORTS_APP.id)
        assert partial is not None
        assert partial.status is ResolutionStatus.PARTIALLY_RESOLVED
        assert partial.target_id == MODULE.id

    def test_nested_symbols_keep_parent_links(self) -> None:
        graph = build()

        reconstructed = reconstruct_code_graph(*_persist(graph))

        run = reconstructed.node(RUN.id)
        assert run is not None
        assert run.symbol.parent_id == SERVICE.id
        assert reconstructed.node(SERVICE.id) is not None
        assert reconstructed.node(MODULE.id) is not None

    def test_all_supported_symbol_and_relationship_fields_round_trip(self) -> None:
        graph = _full_graph()
        header, nodes, edges = _persist(graph)
        run = next(node for node in nodes if node.symbol_id == RUN.id)
        run.is_async = True
        run.decorators = ["staticmethod"]
        imported = next(node for node in nodes if node.symbol_id == IMPORT.id)
        imported.import_source = "os"
        imported.imported_name = None
        call = next(
            edge for edge in edges if edge.relationship_id == RUN_CALLS_UNKNOWN.id
        )
        call.relationship_metadata = {"callee": "print", "reason": "unknown_name"}

        reconstructed = reconstruct_code_graph(header, nodes, edges)

        restored_run = reconstructed.node(RUN.id)
        restored_import = reconstructed.node(IMPORT.id)
        restored_call = reconstructed.edge(RUN_CALLS_UNKNOWN.id)
        assert restored_run is not None
        assert restored_run.symbol.is_async is True
        assert restored_run.symbol.decorators == ("staticmethod",)
        assert restored_import is not None
        assert restored_import.symbol.kind is SymbolKind.IMPORT
        assert restored_import.symbol.import_source == "os"
        assert restored_import.symbol.imported_name is None
        assert restored_call is not None
        assert restored_call.metadata == {"callee": "print", "reason": "unknown_name"}
        web = reconstructed.node(WEB.id)
        assert web is not None
        assert web.language is Language.TYPESCRIPT

    def test_ordering_is_deterministic_regardless_of_row_order(self) -> None:
        graph = build()
        header, nodes, edges = _persist(graph)

        first = reconstruct_code_graph(header, nodes, edges)
        second = reconstruct_code_graph(
            header, list(reversed(nodes)), list(reversed(edges))
        )

        assert first == second == graph
        assert first.nodes == graph.nodes
        assert first.edges == graph.edges


class TestInvalidPersistedData:
    def test_invalid_symbol_kind_is_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        nodes[0].kind = "not_a_kind"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert exc_info.value.graph_id == header.id
        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_invalid_language_is_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        nodes[0].language = "cobol"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_invalid_relationship_type_is_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        edges[0].type = "extends"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_invalid_resolution_status_is_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        edges[0].status = "maybe"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, ValueError)

    def test_missing_source_reference_is_corrupt(self) -> None:
        graph = build()
        ghost = make_symbol("ghost")
        dangling = make_relationship(RelationshipType.CALLS, ghost, HELPER)
        header, nodes, edges = _persist(graph)
        header.edge_count += 1
        edges.append(edge_to_model(header.id, GraphEdge(dangling)))

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, GraphInvariantError)
        assert "missing_source_node" in str(exc_info.value.__cause__)

    def test_missing_target_reference_is_corrupt(self) -> None:
        graph = build()
        ghost = make_symbol("ghost")
        dangling = make_relationship(RelationshipType.CALLS, RUN, ghost)
        header, nodes, edges = _persist(graph)
        header.edge_count += 1
        edges.append(edge_to_model(header.id, GraphEdge(dangling)))

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, GraphInvariantError)
        assert "missing_target_node" in str(exc_info.value.__cause__)

    def test_invalid_source_positions_are_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        nodes[0].start_line = -1

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, ValueError)

        header, nodes, edges = _persist(build())
        nodes[0].end_line = 0
        nodes[0].start_line = 4

        with pytest.raises(CorruptCodeGraphError):
            reconstruct_code_graph(header, nodes, edges)

    def test_inconsistent_containment_is_corrupt(self) -> None:
        graph = build()
        mismatch = make_relationship(RelationshipType.CONTAINS, MODULE, RUN)
        header, nodes, edges = _persist(graph)
        header.edge_count += 1
        edges.append(edge_to_model(header.id, GraphEdge(mismatch)))

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, GraphInvariantError)
        assert "containment_mismatch" in str(exc_info.value.__cause__)

    def test_unsupported_format_version_is_not_treated_as_corruption(self) -> None:
        header, nodes, edges = _persist(build(), format_version=99)

        with pytest.raises(UnsupportedGraphFormatError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert exc_info.value.format_version == 99


class TestErrorHandling:
    def test_original_exception_is_preserved(self) -> None:
        header, nodes, edges = _persist(build())
        nodes[0].kind = "not_a_kind"  # type: ignore[assignment]

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert exc_info.value.__cause__ is not None
        assert "not_a_kind" in str(exc_info.value.__cause__)

    def test_unrelated_programming_errors_are_not_converted(self) -> None:
        header, nodes, edges = _persist(build())

        with pytest.raises(TypeError):
            reconstruct_code_graph(header, None, edges)  # type: ignore[arg-type]

        with pytest.raises(AttributeError):
            reconstruct_code_graph(
                header,
                [object(), *nodes[1:]],  # type: ignore[list-item]
                edges,
            )

    def test_incomplete_header_counts_are_corrupt(self) -> None:
        header, nodes, edges = _persist(build())
        header.node_count += 1

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            reconstruct_code_graph(header, nodes, edges)

        assert isinstance(exc_info.value.__cause__, ValueError)
