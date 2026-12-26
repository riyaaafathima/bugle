from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure import (
    SqlAlchemyAnalysisJobOutboxStore,
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyAnalysisUnitOfWorkFactory,
)
from bugle.modules.code_intelligence.application import (
    DiagnosticStage,
    StageDiagnostic,
    symbol_to_json,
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
from bugle.modules.code_intelligence.infrastructure import (
    CodeGraphModel,
    SqlAlchemyGraphStore,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)


@pytest.fixture(scope="session", autouse=True)
def require_code_graphs_table(database_engine: Engine) -> None:
    if not inspect(database_engine).has_table("code_graphs"):
        pytest.skip("code_graphs table missing; run `alembic upgrade head`")


@pytest.fixture
def worker_engine(database_engine: Engine) -> Iterator[Engine]:
    engine = create_engine(database_engine.url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture
def worker_sessions(worker_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=worker_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def committed_repositories(
    worker_sessions: sessionmaker[Session],
) -> Iterator[list[UUID]]:
    created: list[UUID] = []
    yield created
    with session_scope(worker_sessions) as session:
        session.execute(delete(RepositoryModel).where(RepositoryModel.id.in_(created)))


def _graph() -> CodeGraph:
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


def _register(
    sessions: sessionmaker[Session], created: list[UUID]
) -> tuple[Repository, AnalysisJob]:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    job = AnalysisJob(repository_id=repository.id)
    with session_scope(sessions) as session:
        SqlAlchemyRepositoryStore(session).save(repository)
        SqlAlchemyAnalysisJobStore(session).save(job)
    created.append(repository.id)
    return repository, job


def _graph_header(
    sessions: sessionmaker[Session], job_id: UUID
) -> CodeGraphModel | None:
    with sessions() as session:
        return session.scalars(
            select(CodeGraphModel).where(CodeGraphModel.analysis_job_id == job_id)
        ).one_or_none()


class TestSharedSession:
    def test_exposes_jobs_repositories_and_graphs(
        self, worker_sessions: sessionmaker[Session]
    ) -> None:
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

        with factory() as uow:
            assert isinstance(uow.jobs, SqlAlchemyAnalysisJobStore)
            assert isinstance(uow.repositories, SqlAlchemyRepositoryStore)
            assert isinstance(uow.graphs, SqlAlchemyGraphStore)
            assert isinstance(uow.outbox, SqlAlchemyAnalysisJobOutboxStore)

    def test_stores_share_the_same_session(
        self, worker_sessions: sessionmaker[Session]
    ) -> None:
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

        with factory() as uow:
            assert uow.jobs._session is uow.repositories._session
            assert uow.jobs._session is uow.graphs._session
            assert uow.jobs._session is uow.outbox._session


class TestCommitAndRollback:
    def test_successful_exit_commits_jobs_repositories_and_graphs(
        self,
        worker_sessions: sessionmaker[Session],
        committed_repositories: list[UUID],
    ) -> None:
        repository, job = _register(worker_sessions, committed_repositories)
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)
        graph = _graph()

        with factory() as uow:
            current = uow.jobs.get_by_id(job.id)
            assert current is not None
            uow.jobs.save(current.start())
            stored = uow.repositories.get_by_id(repository.id)
            assert stored is not None
            stored.status = RepositoryStatus.READY
            uow.repositories.save(stored)
            uow.graphs.save(job.id, graph, ())

        with worker_sessions() as session:
            loaded_job = SqlAlchemyAnalysisJobStore(session).get_by_id(job.id)
            loaded_repository = SqlAlchemyRepositoryStore(session).get_by_id(
                repository.id
            )
            loaded_graph = SqlAlchemyGraphStore(session).get_by_analysis_job_id(job.id)

        assert loaded_job is not None
        assert loaded_job.status.value == "running"
        assert loaded_repository is not None
        assert loaded_repository.status is RepositoryStatus.READY
        assert loaded_graph is not None
        assert loaded_graph.graph == graph

    def test_exception_rolls_back_jobs_repositories_and_graphs(
        self,
        worker_sessions: sessionmaker[Session],
        committed_repositories: list[UUID],
    ) -> None:
        repository, job = _register(worker_sessions, committed_repositories)
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

        with pytest.raises(RuntimeError, match="boom"), factory() as uow:
            current = uow.jobs.get_by_id(job.id)
            assert current is not None
            uow.jobs.save(current.start())
            stored = uow.repositories.get_by_id(repository.id)
            assert stored is not None
            stored.status = RepositoryStatus.READY
            uow.repositories.save(stored)
            uow.graphs.save(job.id, _graph(), ())
            raise RuntimeError("boom")

        with worker_sessions() as session:
            loaded_job = SqlAlchemyAnalysisJobStore(session).get_by_id(job.id)
            loaded_repository = SqlAlchemyRepositoryStore(session).get_by_id(
                repository.id
            )

        assert loaded_job is not None
        assert loaded_job.status.value == "queued"
        assert loaded_repository is not None
        assert loaded_repository.status is RepositoryStatus.PENDING
        assert _graph_header(worker_sessions, job.id) is None

    def test_stores_do_not_commit_independently(
        self,
        worker_sessions: sessionmaker[Session],
        committed_repositories: list[UUID],
    ) -> None:
        _, job = _register(worker_sessions, committed_repositories)
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

        with factory() as uow:
            uow.graphs.save(job.id, _graph(), ())
            assert _graph_header(worker_sessions, job.id) is None

        assert _graph_header(worker_sessions, job.id) is not None


class TestSavepoint:
    def test_failed_graph_save_keeps_the_unit_of_work_usable(
        self,
        worker_sessions: sessionmaker[Session],
        committed_repositories: list[UUID],
    ) -> None:
        repository, job = _register(worker_sessions, committed_repositories)
        factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)
        graph = _graph()
        invalid = StageDiagnostic(
            stage=DiagnosticStage.GRAPH_CONSTRUCTION,
            code="orphan_node",
            path="app.py",
            subject_id=graph.nodes[0].id,
            context={"symbol": symbol_to_json(graph.nodes[0].symbol)},
        )
        # Break the stored code after construction so the CHECK fails on insert.
        object.__setattr__(invalid, "code", "Not_Valid")

        with factory() as uow:
            stored = uow.repositories.get_by_id(repository.id)
            assert stored is not None
            stored.status = RepositoryStatus.READY
            uow.repositories.save(stored)

            with pytest.raises(IntegrityError):
                uow.graphs.save(job.id, _graph(), (invalid,))

            assert uow.graphs.get_by_analysis_job_id(job.id) is None
            uow.graphs.save(job.id, graph, ())
            loaded = uow.jobs.get_by_id(job.id)
            assert loaded is not None

        with worker_sessions() as session:
            loaded_repository = SqlAlchemyRepositoryStore(session).get_by_id(
                repository.id
            )
            loaded_graph = SqlAlchemyGraphStore(session).get_by_analysis_job_id(job.id)

        assert loaded_repository is not None
        assert loaded_repository.status is RepositoryStatus.READY
        assert loaded_graph is not None
