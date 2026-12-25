from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure import SqlAlchemyAnalysisJobStore
from bugle.modules.code_intelligence.application import (
    GRAPH_FORMAT_VERSION,
    CorruptCodeGraphError,
    DiagnosticStage,
    GraphSnapshot,
    GraphSnapshotExistsError,
    StageDiagnostic,
    UnsupportedGraphFormatError,
    symbol_to_json,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    CodeRelationship,
    GraphEdge,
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
from bugle.modules.code_intelligence.infrastructure import (
    GRAPH_JOB_UNIQUE,
    CodeGraphDiagnosticModel,
    CodeGraphEdgeModel,
    CodeGraphModel,
    CodeGraphNodeModel,
    DiagnosticSubjectType,
    SqlAlchemyGraphStore,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyGraphStore:
    return SqlAlchemyGraphStore(db_session)


@pytest.fixture
def analysis_job_id(db_session: Session) -> UUID:
    return _create_succeeded_job(db_session)


def _create_succeeded_job(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    job = (
        AnalysisJob(repository_id=repository.id)
        .start()
        .record_commit("0123456789abcdef0123456789abcdef01234567")
        .succeed()
    )
    SqlAlchemyAnalysisJobStore(session).save(job)
    return job.id


def _symbol(
    name: str,
    kind: SymbolKind = SymbolKind.FUNCTION,
    *,
    parent: Symbol | None = None,
    path: str = "app.py",
    line: int = 0,
    language: Language = Language.PYTHON,
    is_async: bool = False,
    decorators: tuple[str, ...] = (),
    import_source: str | None = None,
    imported_name: str | None = None,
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
        end=SourcePosition(line + 1, 0),
        parent_id=parent.id if parent else None,
        is_async=is_async,
        decorators=decorators,
        import_source=import_source,
        imported_name=imported_name,
    )


def _relationship(
    relationship_type: RelationshipType,
    source: Symbol,
    target: Symbol | None,
    *,
    status: ResolutionStatus | None = None,
    metadata: dict[str, str] | None = None,
    line: int = 1,
) -> CodeRelationship:
    if status is None:
        status = ResolutionStatus.RESOLVED if target else ResolutionStatus.UNRESOLVED
    key = target.id if target else "missing"
    return CodeRelationship(
        id=relationship_id(relationship_type, source.id, key, 0),
        type=relationship_type,
        source_id=source.id,
        target_id=target.id if target else None,
        path=source.path,
        start=SourcePosition(line, 4),
        end=SourcePosition(line, 12),
        status=status,
        metadata=metadata or {},
    )


MODULE = _symbol("app", SymbolKind.MODULE, line=0)
SERVICE = _symbol(
    "Service",
    SymbolKind.CLASS,
    parent=MODULE,
    line=1,
)
RUN = _symbol(
    "run",
    SymbolKind.METHOD,
    parent=SERVICE,
    line=2,
    is_async=True,
    decorators=("staticmethod",),
)
IMPORTED = _symbol(
    "os",
    SymbolKind.IMPORT,
    parent=MODULE,
    line=4,
    import_source="os",
    imported_name=None,
)
CONTAINS_SERVICE = _relationship(RelationshipType.CONTAINS, MODULE, SERVICE, line=1)
CONTAINS_RUN = _relationship(RelationshipType.CONTAINS, SERVICE, RUN, line=2)
UNRESOLVED_CALL = _relationship(
    RelationshipType.CALLS,
    RUN,
    None,
    metadata={"callee": "missing", "reason": "unknown_name"},
    line=3,
)


def _graph() -> CodeGraph:
    return CodeGraph(
        [GraphNode(symbol) for symbol in (MODULE, SERVICE, RUN, IMPORTED)],
        [
            GraphEdge(CONTAINS_SERVICE),
            GraphEdge(CONTAINS_RUN),
            GraphEdge(UNRESOLVED_CALL),
        ],
    )


def _diagnostics() -> tuple[StageDiagnostic, ...]:
    return (
        StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code="unnamed_declaration",
            path="app.py",
            language=Language.PYTHON,
            start=SourcePosition(8, 0),
            context={"node_type": "function_definition"},
        ),
        StageDiagnostic(
            stage=DiagnosticStage.RELATIONSHIP_EXTRACTION,
            code="missing_symbols",
            path="app.py",
            language=Language.PYTHON,
        ),
        StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code="orphan_node",
            path="app.py",
            language=Language.PYTHON,
            start=RUN.start,
            end=RUN.end,
            subject_id=RUN.id,
            context={"symbol": symbol_to_json(RUN)},
        ),
    )


def _header(session: Session, analysis_job_id: UUID) -> CodeGraphModel | None:
    return session.scalars(
        select(CodeGraphModel).where(CodeGraphModel.analysis_job_id == analysis_job_id)
    ).one_or_none()


def _count(
    session: Session,
    model: type[CodeGraphNodeModel]
    | type[CodeGraphEdgeModel]
    | type[CodeGraphDiagnosticModel],
    graph_id: UUID,
) -> int:
    return session.scalar(
        select(func.count()).select_from(model).where(model.graph_id == graph_id)
    )


def _graph_count(session: Session, analysis_job_id: UUID) -> int:
    return session.scalar(
        select(func.count())
        .select_from(CodeGraphModel)
        .where(CodeGraphModel.analysis_job_id == analysis_job_id)
    )


def _node_count_for_job(session: Session, analysis_job_id: UUID) -> int:
    return session.scalar(
        select(func.count())
        .select_from(CodeGraphNodeModel)
        .join(CodeGraphModel, CodeGraphNodeModel.graph_id == CodeGraphModel.id)
        .where(CodeGraphModel.analysis_job_id == analysis_job_id)
    )


class TestSave:
    def test_persists_nodes_edges_and_header_counts(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        graph = _graph()
        diagnostics = _diagnostics()

        store.save(analysis_job_id, graph, diagnostics)

        header = _header(db_session, analysis_job_id)
        assert header is not None
        assert header.format_version == GRAPH_FORMAT_VERSION
        assert header.node_count == 4
        assert header.edge_count == 3
        assert header.diagnostic_count == 3
        assert header.created_at.tzinfo is not None
        assert _count(db_session, CodeGraphNodeModel, header.id) == 4
        assert _count(db_session, CodeGraphEdgeModel, header.id) == 3
        assert _count(db_session, CodeGraphDiagnosticModel, header.id) == 3

        run = db_session.get(CodeGraphNodeModel, (header.id, RUN.id))
        assert run is not None
        assert run.is_async is True
        assert run.decorators == ["staticmethod"]
        assert run.parent_symbol_id == SERVICE.id

        imported = db_session.get(CodeGraphNodeModel, (header.id, IMPORTED.id))
        assert imported is not None
        assert imported.import_source == "os"
        assert imported.imported_name is None
        assert imported.parent_symbol_id == MODULE.id

    def test_persists_unresolved_relationships_without_a_target(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        store.save(analysis_job_id, _graph(), ())

        header = _header(db_session, analysis_job_id)
        assert header is not None
        edge = db_session.get(CodeGraphEdgeModel, (header.id, UNRESOLVED_CALL.id))
        assert edge is not None
        assert edge.target_symbol_id is None
        assert edge.status == ResolutionStatus.UNRESOLVED
        assert edge.relationship_metadata == {
            "callee": "missing",
            "reason": "unknown_name",
        }

    def test_persists_diagnostics_in_original_order(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        diagnostics = _diagnostics()
        store.save(analysis_job_id, _graph(), diagnostics)

        header = _header(db_session, analysis_job_id)
        assert header is not None
        rows = db_session.scalars(
            select(CodeGraphDiagnosticModel)
            .where(CodeGraphDiagnosticModel.graph_id == header.id)
            .order_by(CodeGraphDiagnosticModel.ordinal)
        ).all()

        assert [row.ordinal for row in rows] == [0, 1, 2]
        assert [row.code for row in rows] == [item.code for item in diagnostics]
        assert rows[0].subject_id is None
        assert rows[0].subject_type is None
        assert rows[0].context == {"node_type": "function_definition"}
        assert rows[2].subject_id == RUN.id
        assert rows[2].subject_type == DiagnosticSubjectType.SYMBOL
        assert rows[1].language == Language.PYTHON
        assert rows[1].message is None
        assert rows[1].start_line is None

    def test_store_does_not_commit(
        self, store: SqlAlchemyGraphStore, analysis_job_id: UUID
    ) -> None:
        store.save(analysis_job_id, _graph(), _diagnostics())

        with get_session_factory()() as other_session:
            visible = other_session.scalars(
                select(CodeGraphModel).where(
                    CodeGraphModel.analysis_job_id == analysis_job_id
                )
            ).one_or_none()
            assert visible is None


class TestDuplicateAndIntegrity:
    def test_rejects_a_second_snapshot_for_the_same_job(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        store.save(analysis_job_id, _graph(), _diagnostics())

        with pytest.raises(GraphSnapshotExistsError) as exc_info:
            store.save(analysis_job_id, _graph(), ())

        assert exc_info.value.analysis_job_id == analysis_job_id
        assert isinstance(exc_info.value.__cause__, IntegrityError)
        header = _header(db_session, analysis_job_id)
        assert header is not None
        assert header.diagnostic_count == 3
        loaded = store.get_by_analysis_job_id(analysis_job_id)
        assert loaded is not None
        assert loaded.graph == _graph()

    def test_unrelated_integrity_errors_are_not_classified_as_duplicates(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        invalid = StageDiagnostic(
            stage=DiagnosticStage.SYMBOL_EXTRACTION,
            code="Not_Valid",
            path="app.py",
            language=Language.PYTHON,
        )

        with pytest.raises(IntegrityError) as exc_info:
            store.save(analysis_job_id, _graph(), (invalid,))

        assert exc_info.value.orig.diag.constraint_name != GRAPH_JOB_UNIQUE  # type: ignore[union-attr]
        assert _header(db_session, analysis_job_id) is None
        store.save(analysis_job_id, _graph(), ())
        assert store.get_by_analysis_job_id(analysis_job_id) is not None

    def test_failed_save_rolls_back_the_savepoint_and_keeps_the_session_usable(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        invalid = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code="orphan_node",
            path="app.py",
            subject_id=RUN.id,
            context={"symbol": symbol_to_json(RUN)},
        )
        # Break the stored code after construction so the CHECK fails on insert.
        object.__setattr__(invalid, "code", "Not_Valid")

        with pytest.raises(IntegrityError):
            store.save(analysis_job_id, _graph(), (invalid,))

        assert _header(db_session, analysis_job_id) is None
        assert _node_count_for_job(db_session, analysis_job_id) == 0
        store.save(analysis_job_id, _graph(), _diagnostics())
        loaded = store.get_by_analysis_job_id(analysis_job_id)
        assert loaded is not None
        assert loaded.diagnostics == _diagnostics()
        assert _graph_count(db_session, analysis_job_id) == 1


class TestRetrieval:
    def test_returns_none_when_no_graph_exists(
        self, store: SqlAlchemyGraphStore, analysis_job_id: UUID
    ) -> None:
        assert store.get_by_analysis_job_id(analysis_job_id) is None
        assert store.get_by_analysis_job_id(uuid4()) is None

    def test_rejects_an_unsupported_format_version(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        db_session.add(
            CodeGraphModel(
                id=uuid4(),
                analysis_job_id=analysis_job_id,
                format_version=99,
                node_count=0,
                edge_count=0,
                diagnostic_count=0,
                created_at=datetime.now(UTC),
            )
        )
        db_session.flush()

        with pytest.raises(UnsupportedGraphFormatError) as exc_info:
            store.get_by_analysis_job_id(analysis_job_id)

        assert exc_info.value.format_version == 99

    def test_retrieves_associated_records_as_a_snapshot(
        self, store: SqlAlchemyGraphStore, analysis_job_id: UUID
    ) -> None:
        graph = _graph()
        diagnostics = _diagnostics()
        store.save(analysis_job_id, graph, diagnostics)

        loaded = store.get_by_analysis_job_id(analysis_job_id)

        assert loaded == GraphSnapshot(
            analysis_job_id=analysis_job_id,
            graph=graph,
            diagnostics=diagnostics,
        )
        assert loaded is not None
        unresolved = loaded.graph.edge(UNRESOLVED_CALL.id)
        assert unresolved is not None
        assert unresolved.target_id is None
        imported = loaded.graph.node(IMPORTED.id)
        assert imported is not None
        assert imported.symbol.import_source == "os"
        run = loaded.graph.node(RUN.id)
        assert run is not None
        assert run.symbol.decorators == ("staticmethod",)
        assert run.symbol.is_async is True

    def test_missing_job_foreign_key_is_not_a_duplicate_snapshot(
        self, store: SqlAlchemyGraphStore, db_session: Session
    ) -> None:
        missing_job_id = uuid4()

        with pytest.raises(IntegrityError) as exc_info:
            store.save(missing_job_id, _graph(), ())

        assert (
            exc_info.value.orig.diag.constraint_name  # type: ignore[union-attr]
            == "fk_code_graphs_analysis_job_id_analysis_jobs"
        )
        assert store.get_by_analysis_job_id(missing_job_id) is None
        db_session.execute(text("SELECT 1"))

    def test_invalid_enum_hydration_raises_corrupt_graph_error(
        self,
        store: SqlAlchemyGraphStore,
        db_session: Session,
        analysis_job_id: UUID,
    ) -> None:
        store.save(analysis_job_id, _graph(), _diagnostics())
        header = _header(db_session, analysis_job_id)
        assert header is not None
        db_session.execute(
            text("ALTER TABLE code_graph_diagnostics DROP CONSTRAINT diagnostic_stage")
        )
        db_session.execute(
            text(
                "UPDATE code_graph_diagnostics SET stage = 'not_a_stage' "
                "WHERE graph_id = :graph_id AND ordinal = 0"
            ),
            {"graph_id": header.id},
        )
        db_session.expire_all()

        with pytest.raises(CorruptCodeGraphError) as exc_info:
            store.get_by_analysis_job_id(analysis_job_id)

        assert exc_info.value.graph_id == header.id
        assert isinstance(exc_info.value.__cause__, LookupError)
