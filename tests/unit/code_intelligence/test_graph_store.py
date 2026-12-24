import ast
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from bugle.modules.code_intelligence.application import (
    GRAPH_FORMAT_VERSION,
    SUPPORTED_GRAPH_FORMAT_VERSIONS,
    DiagnosticStage,
    GraphSnapshot,
    GraphSnapshotExistsError,
    GraphStore,
    StageDiagnostic,
    UnsupportedGraphFormatError,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    GraphNode,
    Language,
    SourcePosition,
    Symbol,
    SymbolKind,
    symbol_id,
)

GRAPH_STORE_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "code_intelligence"
    / "application"
    / "graph_store.py"
)


def make_graph() -> CodeGraph:
    symbol = Symbol(
        id=symbol_id("app.py", SymbolKind.MODULE, "app", 0),
        name="app",
        kind=SymbolKind.MODULE,
        language=Language.PYTHON,
        path="app.py",
        qualified_name="app",
        start=SourcePosition(0, 0),
        end=SourcePosition(1, 0),
        parent_id=None,
    )
    return CodeGraph([GraphNode(symbol)])


class InMemoryGraphStore:
    def __init__(self) -> None:
        self._snapshots: dict[UUID, GraphSnapshot] = {}

    def save(
        self,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        if analysis_job_id in self._snapshots:
            raise GraphSnapshotExistsError(analysis_job_id)
        self._snapshots[analysis_job_id] = GraphSnapshot(
            analysis_job_id=analysis_job_id,
            graph=graph,
            diagnostics=tuple(diagnostics),
        )

    def get_by_analysis_job_id(self, analysis_job_id: UUID) -> GraphSnapshot | None:
        return self._snapshots.get(analysis_job_id)


def test_current_format_version_is_supported() -> None:
    assert GRAPH_FORMAT_VERSION == 1
    assert GRAPH_FORMAT_VERSION in SUPPORTED_GRAPH_FORMAT_VERSIONS


def test_snapshot_keeps_graph_and_ordered_diagnostics() -> None:
    job_id = uuid4()
    graph = make_graph()
    diagnostics = [
        StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code="unnamed_declaration",
            path="app.py",
            language=Language.PYTHON,
        ),
        StageDiagnostic(
            stage=DiagnosticStage.RELATIONSHIP_EXTRACTION,
            code="missing_symbols",
            path="app.py",
            language=Language.PYTHON,
        ),
    ]

    snapshot = GraphSnapshot(
        analysis_job_id=job_id, graph=graph, diagnostics=diagnostics
    )

    assert snapshot.analysis_job_id == job_id
    assert snapshot.graph is graph
    assert snapshot.diagnostics == tuple(diagnostics)
    assert type(snapshot.diagnostics) is tuple


def test_in_memory_store_matches_the_protocol() -> None:
    store: GraphStore = InMemoryGraphStore()
    job_id = uuid4()
    graph = make_graph()
    diagnostic = StageDiagnostic(
        stage=DiagnosticStage.GRAPH_CONSTRUCTION,
        code="orphan_node",
        path="app.py",
        language=Language.PYTHON,
        subject_id=graph.nodes[0].id,
    )

    store.save(job_id, graph, (diagnostic,))
    loaded = store.get_by_analysis_job_id(job_id)

    assert loaded == GraphSnapshot(
        analysis_job_id=job_id, graph=graph, diagnostics=(diagnostic,)
    )
    assert store.get_by_analysis_job_id(uuid4()) is None


def test_saving_a_second_snapshot_for_the_same_job_is_rejected() -> None:
    store = InMemoryGraphStore()
    job_id = uuid4()
    graph = make_graph()
    store.save(job_id, graph, ())

    with pytest.raises(GraphSnapshotExistsError) as exc_info:
        store.save(job_id, graph, ())

    assert exc_info.value.analysis_job_id == job_id
    assert str(exc_info.value) == (
        f"A code graph snapshot already exists for analysis job {job_id}."
    )


def test_unsupported_format_error_exposes_the_stored_version() -> None:
    error = UnsupportedGraphFormatError(99)

    assert error.format_version == 99
    assert str(error) == "Graph format version 99 is not supported."


def test_graph_store_protocol_does_not_depend_on_sqlalchemy() -> None:
    tree = ast.parse(GRAPH_STORE_MODULE.read_text())
    imported = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported.update(
        node.module.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )

    assert "sqlalchemy" not in imported
    assert "bugle.infrastructure" not in GRAPH_STORE_MODULE.read_text()
    assert "JSONB" not in GRAPH_STORE_MODULE.read_text()
