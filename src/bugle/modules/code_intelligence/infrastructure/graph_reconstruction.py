from collections.abc import Sequence

from bugle.modules.code_intelligence.application.exceptions import (
    CorruptCodeGraphError,
    UnsupportedGraphFormatError,
)
from bugle.modules.code_intelligence.application.graph_store import (
    SUPPORTED_GRAPH_FORMAT_VERSIONS,
)
from bugle.modules.code_intelligence.domain import CodeGraph
from bugle.modules.code_intelligence.infrastructure.graph_mappers import (
    edge_to_domain,
    node_to_domain,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
)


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
    except (TypeError, ValueError, KeyError) as exc:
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
