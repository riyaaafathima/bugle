from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.modules.code_intelligence.application.exceptions import (
    CorruptCodeGraphError,
    GraphSnapshotExistsError,
)
from bugle.modules.code_intelligence.application.graph_store import (
    GRAPH_FORMAT_VERSION,
    GraphSnapshot,
)
from bugle.modules.code_intelligence.application.stage_diagnostics import (
    StageDiagnostic,
)
from bugle.modules.code_intelligence.domain import CodeGraph
from bugle.modules.code_intelligence.infrastructure.graph_mappers import (
    diagnostic_to_model,
    edge_to_model,
    graph_header_to_model,
    node_to_model,
)
from bugle.modules.code_intelligence.infrastructure.graph_reconstruction import (
    reconstruct_code_graph,
    reconstruct_stage_diagnostics,
)
from bugle.modules.code_intelligence.infrastructure.models import (
    CodeGraphDiagnosticModel,
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
)

GRAPH_JOB_UNIQUE = "uq_code_graphs_analysis_job_id"


class SqlAlchemyGraphStore:
    """Persists immutable code-graph snapshots with a caller-owned Session.

    Methods flush so database errors surface immediately, but never commit:
    the caller decides when the unit of work is committed or rolled back.
    ``save`` runs inside a savepoint, so a failed graph write leaves the
    caller's transaction usable.

    ``begin_nested()`` flushes pending session changes before the savepoint
    starts. Those earlier writes are not undone if graph persistence fails.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        diagnostic_rows = tuple(diagnostics)
        try:
            with self._session.begin_nested():
                self._insert_snapshot(analysis_job_id, graph, diagnostic_rows)
                self._session.flush()
        except IntegrityError as exc:
            if _violated_constraint(exc) == GRAPH_JOB_UNIQUE:
                raise GraphSnapshotExistsError(analysis_job_id) from exc
            raise

    def get_by_analysis_job_id(self, analysis_job_id: UUID) -> GraphSnapshot | None:
        header = self._session.scalars(
            select(CodeGraphModel).where(
                CodeGraphModel.analysis_job_id == analysis_job_id
            )
        ).one_or_none()
        if header is None:
            return None

        try:
            nodes = self._session.scalars(
                select(CodeGraphNodeModel)
                .where(CodeGraphNodeModel.graph_id == header.id)
                .order_by(
                    CodeGraphNodeModel.path,
                    CodeGraphNodeModel.start_line,
                    CodeGraphNodeModel.start_column,
                    CodeGraphNodeModel.symbol_id,
                )
            ).all()
            edges = self._session.scalars(
                select(CodeGraphEdgeModel)
                .where(CodeGraphEdgeModel.graph_id == header.id)
                .order_by(
                    CodeGraphEdgeModel.path,
                    CodeGraphEdgeModel.start_line,
                    CodeGraphEdgeModel.start_column,
                    CodeGraphEdgeModel.relationship_id,
                )
            ).all()
            diagnostics = self._session.scalars(
                select(CodeGraphDiagnosticModel)
                .where(CodeGraphDiagnosticModel.graph_id == header.id)
                .order_by(CodeGraphDiagnosticModel.ordinal)
            ).all()
        except LookupError as exc:
            # SQLAlchemy Enum raises LookupError while hydrating unknown values,
            # before diagnostic_to_domain() or reconstruct_code_graph() run.
            raise CorruptCodeGraphError(header.id) from exc
        return GraphSnapshot(
            analysis_job_id=header.analysis_job_id,
            graph=reconstruct_code_graph(header, nodes, edges),
            diagnostics=reconstruct_stage_diagnostics(header, diagnostics),
        )

    def _insert_snapshot(
        self,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: tuple[StageDiagnostic, ...],
    ) -> None:
        graph_id = uuid4()
        self._session.add(
            graph_header_to_model(
                graph_id=graph_id,
                analysis_job_id=analysis_job_id,
                format_version=GRAPH_FORMAT_VERSION,
                node_count=len(graph.nodes),
                edge_count=len(graph.edges),
                diagnostic_count=len(diagnostics),
                created_at=datetime.now(UTC),
            )
        )
        self._session.flush()
        self._session.add_all(node_to_model(graph_id, node) for node in graph.nodes)
        self._session.flush()
        self._session.add_all(edge_to_model(graph_id, edge) for edge in graph.edges)
        self._session.flush()
        self._session.add_all(
            diagnostic_to_model(graph_id, ordinal, diagnostic)
            for ordinal, diagnostic in enumerate(diagnostics)
        )


def _violated_constraint(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
