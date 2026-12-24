import os
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete
from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.application import RunAnalysisJob
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import (
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyAnalysisUnitOfWorkFactory,
)
from bugle.modules.code_intelligence.application import FileDiscovery, ParseFiles
from bugle.modules.code_intelligence.infrastructure import TreeSitterParser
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
    assert stored_job.stage is AnalysisStage.PARSING
    assert stored_job.commit_sha == _git("rev-parse", "HEAD", cwd=source)
    assert stored_repository is not None
    assert stored_repository.status is RepositoryStatus.READY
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
    assert git.workspace_existed == [True]
    assert list((tmp_path / "workspaces").iterdir()) == []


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
