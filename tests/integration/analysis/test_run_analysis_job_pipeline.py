import os
import subprocess
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.application import RunAnalysisJob
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import (
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyAnalysisUnitOfWorkFactory,
)
from bugle.modules.code_intelligence.application import (
    ExtractRelationships,
    ExtractSymbols,
    FileDiscovery,
    GraphBuilder,
    GraphSnapshot,
    ParseFiles,
    StageDiagnostic,
)
from bugle.modules.code_intelligence.domain import CodeGraph
from bugle.modules.code_intelligence.infrastructure import (
    CodeGraphModel,
    SqlAlchemyGraphStore,
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)
from bugle.modules.repository.application import CloneRepository
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
    SubprocessGitClient,
    TemporaryWorkspaceFactory,
)

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "Bugle Test",
    "GIT_AUTHOR_EMAIL": "bugle@example.test",
    "GIT_COMMITTER_NAME": "Bugle Test",
    "GIT_COMMITTER_EMAIL": "bugle@example.test",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=GIT_ENV
    ).stdout.strip()


class LocalMirrorGitClient:
    """Serves canonical GitHub URLs from local repositories, using real ``git``."""

    def __init__(self, mirrors: dict[str, Path]) -> None:
        self._mirrors = mirrors
        self._git = SubprocessGitClient(timeout_seconds=30, allow_local=True)
        self.before_clone: Callable[[], None] = lambda: None
        self.resolved_paths: list[Path] = []
        self.workspace_existed: list[bool] = []
        self.resolve_error: Exception | None = None

    def clone(self, remote_url: str, destination: Path) -> None:
        self.before_clone()
        source = self._mirrors.get(remote_url, destination.parent / "missing-repo")
        self._git.clone(str(source), destination)

    def resolve_head(self, repository_path: Path) -> str:
        self.resolved_paths.append(repository_path)
        self.workspace_existed.append(
            repository_path.is_dir() and (repository_path / "README.md").is_file()
        )
        if self.resolve_error is not None:
            raise self.resolve_error
        return self._git.resolve_head(repository_path)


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


@pytest.fixture
def source_repository(tmp_path: Path) -> tuple[str, Path]:
    root = tmp_path / "source"
    root.mkdir()
    _git("init", "-b", "main", cwd=root)
    (root / "README.md").write_text("payments api\n", encoding="utf-8")
    (root / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    _git("add", ".", cwd=root)
    _git("commit", "-m", "init", cwd=root)
    return f"https://github.com/example/{uuid4().hex}.git", root


def _register(
    sessions: sessionmaker[Session], created: list[UUID], remote_url: str
) -> tuple[Repository, AnalysisJob]:
    repository = Repository(name="project", remote_url=remote_url)
    job = AnalysisJob(repository_id=repository.id)
    with session_scope(sessions) as session:
        SqlAlchemyRepositoryStore(session).save(repository)
        SqlAlchemyAnalysisJobStore(session).save(job)
    created.append(repository.id)
    return repository, job


def _load(
    sessions: sessionmaker[Session], repository_id: UUID, job_id: UUID
) -> tuple[Repository | None, AnalysisJob | None]:
    with sessions() as session:
        return (
            SqlAlchemyRepositoryStore(session).get_by_id(repository_id),
            SqlAlchemyAnalysisJobStore(session).get_by_id(job_id),
        )


def _load_graph(sessions: sessionmaker[Session], job_id: UUID) -> GraphSnapshot | None:
    with sessions() as session:
        return SqlAlchemyGraphStore(session).get_by_analysis_job_id(job_id)


def _graph_header(
    sessions: sessionmaker[Session], job_id: UUID
) -> CodeGraphModel | None:
    with sessions() as session:
        return session.scalars(
            select(CodeGraphModel).where(CodeGraphModel.analysis_job_id == job_id)
        ).one_or_none()


def _use_case(
    sessions: sessionmaker[Session], git: LocalMirrorGitClient, workspace_root: Path
) -> RunAnalysisJob:
    return RunAnalysisJob(
        SqlAlchemyAnalysisUnitOfWorkFactory(sessions),
        TemporaryWorkspaceFactory(root=workspace_root),
        CloneRepository(git, max_bytes=10 * 1024 * 1024),
        git,
        FileDiscovery(),
        ParseFiles(TreeSitterParser()),
        ExtractSymbols(default_symbol_extractors()),
        ExtractRelationships(default_reference_extractors()),
        GraphBuilder(),
    )


def test_pipeline_clones_and_persists_success_without_holding_a_connection(
    tmp_path: Path,
    worker_engine: Engine,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    bystander, bystander_job = _register(
        worker_sessions,
        committed_repositories,
        f"https://github.com/example/{uuid4().hex}.git",
    )
    git = LocalMirrorGitClient({remote_url: source})
    observed: dict[str, object] = {}

    def inspect_database() -> None:
        observed["checked_out_connections"] = worker_engine.pool.checkedout()
        observed["job_seen_by_others"] = _load(worker_sessions, repository.id, job.id)[
            1
        ]

    git.before_clone = inspect_database

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    assert observed["checked_out_connections"] == 0
    running = observed["job_seen_by_others"]
    assert isinstance(running, AnalysisJob)
    assert running.status is AnalysisJobStatus.RUNNING
    assert running.attempt == 1

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert stored_job == result
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.SUCCEEDED
    assert stored_job.stage is AnalysisStage.BUILDING_GRAPH
    assert stored_job.heartbeat_at is not None
    assert stored_job.started_at is not None
    assert stored_job.heartbeat_at >= stored_job.started_at
    assert stored_job.commit_sha == _git("rev-parse", "HEAD", cwd=source)
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.READY
    snapshot = _load_graph(worker_sessions, job.id)
    assert snapshot is not None
    assert snapshot.analysis_job_id == job.id
    assert snapshot.graph.nodes
    assert git.workspace_existed == [True]
    assert git.resolved_paths[0].name == f"job-{job.id}"
    assert _load(worker_sessions, bystander.id, bystander_job.id) == (
        bystander,
        bystander_job,
    )
    assert list((tmp_path / "workspaces").iterdir()) == []
    assert worker_engine.pool.checkedout() == 0


def test_pipeline_records_clone_failure_and_rerun_is_refused(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
) -> None:
    repository, job = _register(
        worker_sessions,
        committed_repositories,
        f"https://github.com/example/{uuid4().hex}.git",
    )
    git = LocalMirrorGitClient({})
    use_case = _use_case(worker_sessions, git, tmp_path / "workspaces")

    first = use_case.run(job.id)
    second = use_case.run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert first == stored_job
    assert second is None
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.FAILED
    assert stored_job.error_code == "clone_failed"
    assert stored_job.error_message == "Failed to clone the repository."
    assert stored_job.attempt == 1
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.PENDING
    assert _graph_header(worker_sessions, job.id) is None
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_cleans_workspace_after_commit_resolution_failure(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})
    git.resolve_error = RuntimeError("commit resolution failed")

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert result == stored_job
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.FAILED
    assert stored_job.error_code == "internal_error"
    assert stored_job.commit_sha is None
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.PENDING
    assert _graph_header(worker_sessions, job.id) is None
    assert git.workspace_existed == [True]
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_persists_an_empty_graph_for_unsupported_repositories(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
) -> None:
    root = tmp_path / "docs-only"
    root.mkdir()
    _git("init", "-b", "main", cwd=root)
    (root / "README.md").write_text("payments api\n", encoding="utf-8")
    _git("add", ".", cwd=root)
    _git("commit", "-m", "init", cwd=root)
    remote_url = f"https://github.com/example/{uuid4().hex}.git"
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: root})

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    snapshot = _load_graph(worker_sessions, job.id)
    assert result == stored_job
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.SUCCEEDED
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.READY
    assert snapshot is not None
    assert snapshot.graph.nodes == ()
    assert snapshot.graph.edges == ()
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_persists_graph_job_success_and_ready_in_one_transaction(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})
    sessions_seen: dict[str, object] = {}
    original_graph_save = SqlAlchemyGraphStore.save
    original_job_succeed = SqlAlchemyAnalysisJobStore.succeed
    original_repository_save = SqlAlchemyRepositoryStore.save

    def tracking_graph_save(
        self: SqlAlchemyGraphStore,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        sessions_seen["graph"] = self._session
        original_graph_save(self, analysis_job_id, graph, diagnostics)

    def tracking_job_succeed(
        self: SqlAlchemyAnalysisJobStore,
        job_id: UUID,
        *,
        commit_sha: str,
        now: datetime,
    ) -> bool:
        sessions_seen["job"] = self._session
        return original_job_succeed(self, job_id, commit_sha=commit_sha, now=now)

    def tracking_repository_save(
        self: SqlAlchemyRepositoryStore, stored: Repository
    ) -> None:
        if stored.status is RepositoryStatus.READY:
            sessions_seen["repository"] = self._session
        original_repository_save(self, stored)

    monkeypatch.setattr(SqlAlchemyGraphStore, "save", tracking_graph_save)
    monkeypatch.setattr(SqlAlchemyAnalysisJobStore, "succeed", tracking_job_succeed)
    monkeypatch.setattr(SqlAlchemyRepositoryStore, "save", tracking_repository_save)

    _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    assert sessions_seen["graph"] is sessions_seen["job"]
    assert sessions_seen["graph"] is sessions_seen["repository"]
    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.SUCCEEDED
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.READY
    assert _load_graph(worker_sessions, job.id) is not None


def test_pipeline_rolls_back_success_when_graph_persistence_fails(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})

    def failing_save(
        self: SqlAlchemyGraphStore,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        raise RuntimeError("graph persistence failed")

    monkeypatch.setattr(SqlAlchemyGraphStore, "save", failing_save)

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert result == stored_job
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.FAILED
    assert stored_job.error_code == "internal_error"
    assert stored_job.commit_sha is None
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.PENDING
    assert _graph_header(worker_sessions, job.id) is None
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_rolls_back_graph_when_repository_update_fails(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})
    original_save = SqlAlchemyRepositoryStore.save

    def failing_ready_save(self: SqlAlchemyRepositoryStore, stored: Repository) -> None:
        if stored.status is RepositoryStatus.READY:
            raise RuntimeError("repository update failed")
        original_save(self, stored)

    monkeypatch.setattr(SqlAlchemyRepositoryStore, "save", failing_ready_save)

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    assert result == stored_job
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.FAILED
    assert stored_job.commit_sha is None
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.PENDING
    assert _graph_header(worker_sessions, job.id) is None
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_fails_when_a_graph_snapshot_already_exists(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
) -> None:
    remote_url, source = source_repository
    repository, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})
    with session_scope(worker_sessions) as session:
        SqlAlchemyGraphStore(session).save(job.id, CodeGraph(), ())

    result = _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    stored_repository, stored_job = _load(worker_sessions, repository.id, job.id)
    snapshot = _load_graph(worker_sessions, job.id)
    assert result == stored_job
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.FAILED
    assert stored_job.error_code == "internal_error"
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.PENDING
    assert snapshot is not None
    assert snapshot.graph.nodes == ()
    assert list((tmp_path / "workspaces").iterdir()) == []


def test_pipeline_collects_diagnostics_without_failing_the_job(
    tmp_path: Path,
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
    source_repository: tuple[str, Path],
) -> None:
    remote_url, source = source_repository
    _, job = _register(worker_sessions, committed_repositories, remote_url)
    git = LocalMirrorGitClient({remote_url: source})

    _use_case(worker_sessions, git, tmp_path / "workspaces").run(job.id)

    snapshot = _load_graph(worker_sessions, job.id)
    stored_job = _load(worker_sessions, job.repository_id, job.id)[1]
    assert stored_job is not None
    assert stored_job.status is AnalysisJobStatus.SUCCEEDED
    assert snapshot is not None
    assert isinstance(snapshot.diagnostics, tuple)


def test_session_scope_rolls_back_on_error(
    worker_sessions: sessionmaker[Session], committed_repositories: list[UUID]
) -> None:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    committed_repositories.append(repository.id)

    with pytest.raises(RuntimeError), session_scope(worker_sessions) as session:
        SqlAlchemyRepositoryStore(session).save(repository)
        raise RuntimeError("boom")

    with worker_sessions() as session:
        assert SqlAlchemyRepositoryStore(session).get_by_id(repository.id) is None
