import copy
import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from bugle.core.settings import Settings
from bugle.modules.analysis.application import RunAnalysisJob
from bugle.modules.analysis.domain import (
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStage,
)
from bugle.modules.analysis.infrastructure import build_run_analysis_job
from bugle.modules.code_intelligence.application import (
    ExtractRelationships,
    ExtractSymbols,
    FileDiscovery,
    FileDiscoveryError,
    GraphBuilder,
    GraphBuildResult,
    GraphSnapshot,
    GraphSnapshotExistsError,
    ParseFiles,
    ParseResult,
    StageDiagnostic,
)
from bugle.modules.code_intelligence.application.parsing import ParsedFile
from bugle.modules.code_intelligence.application.references import (
    RelationshipExtractionResult,
)
from bugle.modules.code_intelligence.application.stage_diagnostics import (
    collect_stage_diagnostics,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import (
    CodeGraph,
    DiscoveredFile,
    DiscoveryResult,
)
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)
from bugle.modules.repository.application import (
    CloneRepository,
    RemoteRepositoryNotFoundError,
    RepositoryCloneError,
    RepositoryCloneTimeoutError,
    RepositoryWorkspace,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import (
    TemporaryRepositoryWorkspace,
    TemporaryWorkspaceFactory,
)

REMOTE_URL = "https://github.com/Acme/Payments-API"
CANONICAL_URL = "https://github.com/acme/payments-api.git"
COMMIT_SHA = "0123456789abcdef0123456789abcdef01234567"
CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SECRET = "fatal: https://x-access-token:ghs_secret@github.com /tmp/bugle-workspaces"


@dataclass
class State:
    jobs: dict[UUID, AnalysisJob] = field(default_factory=dict)
    repositories: dict[UUID, Repository] = field(default_factory=dict)
    graphs: dict[UUID, GraphSnapshot] = field(default_factory=dict)


class InMemoryJobs:
    def __init__(self, state: State) -> None:
        self._state = state
        self.fail_on_save: Callable[[AnalysisJob], bool] = lambda _job: False

    def claim(self, job_id: UUID, *, now: datetime) -> bool:
        job = self._state.jobs.get(job_id)
        if job is None or job.status is not AnalysisJobStatus.QUEUED:
            return False
        self._state.jobs[job_id] = job.start(now=max(now, job.created_at))
        return True

    def heartbeat(self, job_id: UUID, *, now: datetime) -> bool:
        job = self._state.jobs.get(job_id)
        if job is None or job.status is not AnalysisJobStatus.RUNNING:
            return False
        floor = job.heartbeat_at or job.started_at or job.created_at
        self._state.jobs[job_id] = job.record_heartbeat(now=max(now, floor))
        return True

    def enter_stage(self, job_id: UUID, stage: AnalysisStage, *, now: datetime) -> bool:
        job = self._state.jobs.get(job_id)
        if job is None or job.status is not AnalysisJobStatus.RUNNING:
            return False
        floor = job.heartbeat_at or job.started_at or job.created_at
        updated = job.enter_stage(stage, now=max(now, floor))
        if self.fail_on_save(updated):
            raise RuntimeError(SECRET)
        self._state.jobs[job_id] = updated
        return True

    def succeed(self, job_id: UUID, *, commit_sha: str, now: datetime) -> bool:
        job = self._state.jobs.get(job_id)
        if job is None or job.status is not AnalysisJobStatus.RUNNING:
            return False
        finished = max(now, job.started_at or job.created_at)
        updated = job.record_commit(commit_sha).succeed(now=finished)
        if self.fail_on_save(updated):
            raise RuntimeError(SECRET)
        self._state.jobs[job_id] = updated
        return True

    def fail(
        self,
        job_id: UUID,
        *,
        error_code: str,
        error_message: str,
        now: datetime,
    ) -> bool:
        job = self._state.jobs.get(job_id)
        if job is None or not job.is_active:
            return False
        finished = max(now, job.started_at or job.created_at)
        updated = job.fail(
            error_code=error_code, error_message=error_message, now=finished
        )
        if self.fail_on_save(updated):
            raise RuntimeError(SECRET)
        self._state.jobs[job_id] = updated
        return True

    def save(self, job: AnalysisJob) -> None:
        if self.fail_on_save(job):
            raise RuntimeError(SECRET)
        self._state.jobs[job.id] = job

    def get_by_id(self, job_id: UUID) -> AnalysisJob | None:
        return self._state.jobs.get(job_id)


class InMemoryRepositories:
    def __init__(self, state: State) -> None:
        self._state = state
        self.fail_on_save = False

    def save(self, repository: Repository) -> None:
        if self.fail_on_save:
            raise RuntimeError(SECRET)
        self._state.repositories[repository.id] = repository

    def get_by_id(self, repository_id: UUID) -> Repository | None:
        return self._state.repositories.get(repository_id)

    def get_by_remote_url(self, remote_url: str) -> Repository | None:
        return None


class InMemoryGraphs:
    def __init__(self, state: State) -> None:
        self._state = state
        self.error: Exception | None = None
        self.calls: list[tuple[UUID, CodeGraph, tuple[StageDiagnostic, ...]]] = []

    def save(
        self,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        self.calls.append((analysis_job_id, graph, tuple(diagnostics)))
        if self.error is not None:
            raise self.error
        if analysis_job_id in self._state.graphs:
            raise GraphSnapshotExistsError(analysis_job_id)
        self._state.graphs[analysis_job_id] = GraphSnapshot(
            analysis_job_id=analysis_job_id,
            graph=graph,
            diagnostics=tuple(diagnostics),
        )

    def get_by_analysis_job_id(self, analysis_job_id: UUID) -> GraphSnapshot | None:
        return self._state.graphs.get(analysis_job_id)


@dataclass
class FakeUnitOfWork:
    jobs: InMemoryJobs
    repositories: InMemoryRepositories
    graphs: InMemoryGraphs
    outbox: object | None = None


class FakeTransactions:
    """Each unit of work edits a copy that is published only on a clean exit."""

    def __init__(self) -> None:
        self.committed = State()
        self.open_count = 0
        self.commits = 0
        self.fail_on_save: Callable[[AnalysisJob], bool] = lambda _job: False
        self.fail_on_enter = False
        self.fail_graph_save: Exception | None = None
        self.fail_repository_save = False
        self.opened: list[FakeUnitOfWork] = []

    @contextmanager
    def __call__(self) -> Iterator[FakeUnitOfWork]:
        if self.fail_on_enter:
            raise RuntimeError("database unavailable")
        working = State(
            jobs=dict(self.committed.jobs),
            repositories=dict(self.committed.repositories),
            graphs=dict(self.committed.graphs),
        )
        jobs = InMemoryJobs(working)
        jobs.fail_on_save = self.fail_on_save
        repositories = InMemoryRepositories(working)
        repositories.fail_on_save = self.fail_repository_save
        graphs = InMemoryGraphs(working)
        graphs.error = self.fail_graph_save
        uow = FakeUnitOfWork(jobs, repositories, graphs)
        self.opened.append(uow)
        self.open_count += 1
        try:
            yield uow
        finally:
            self.open_count -= 1
        self.committed = working
        self.commits += 1


class FakeGitClient:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, Path]] = []
        self.on_clone: Callable[[], None] = lambda: None

    def clone(self, remote_url: str, destination: Path) -> None:
        self.calls.append((remote_url, destination))
        self.on_clone()
        (destination / "README.md").write_text("payments api\n", encoding="utf-8")
        (destination / "app.py").write_text(
            "def run():\n    return 1\n", encoding="utf-8"
        )
        if self.error is not None:
            raise self.error


class FakeCommitResolver:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.paths: list[Path] = []
        self.workspace_existed: list[bool] = []
        self.on_resolve: Callable[[], None] = lambda: None

    def resolve_head(self, repository_path: Path) -> str:
        self.paths.append(repository_path)
        self.workspace_existed.append(repository_path.is_dir())
        assert (repository_path / "README.md").is_file()
        self.on_resolve()
        if self.error is not None:
            raise self.error
        return COMMIT_SHA


class RecordingDiscovery:
    def __init__(self, inner: FileDiscovery | None = None) -> None:
        self.inner = inner or FileDiscovery()
        self.workspaces: list[RepositoryWorkspace] = []
        self.result: DiscoveryResult | None = None
        self.error: Exception | None = None
        self.on_discover: Callable[[RepositoryWorkspace], None] = lambda _workspace: (
            None
        )

    def discover(self, workspace: RepositoryWorkspace) -> DiscoveryResult:
        self.workspaces.append(workspace)
        self.on_discover(workspace)
        if self.error is not None:
            raise self.error
        self.result = self.inner.discover(workspace)
        return self.result


class RecordingParseFiles:
    def __init__(self, inner: ParseFiles | None = None) -> None:
        self.inner = inner or ParseFiles(TreeSitterParser())
        self.calls: list[tuple[RepositoryWorkspace, DiscoveryResult]] = []
        self.result: ParseResult | None = None
        self.error: Exception | None = None
        self.on_parse: Callable[[RepositoryWorkspace], None] = lambda _workspace: None

    def parse(
        self, workspace: RepositoryWorkspace, discovery: DiscoveryResult
    ) -> ParseResult:
        self.calls.append((workspace, discovery))
        self.on_parse(workspace)
        if self.error is not None:
            raise self.error
        self.result = self.inner.parse(workspace, discovery)
        return self.result


class RecordingExtractSymbols:
    def __init__(self, inner: ExtractSymbols | None = None) -> None:
        self.inner = inner or ExtractSymbols(default_symbol_extractors())
        self.parse_results: list[ParseResult] = []
        self.result: SymbolExtractionResult | None = None
        self.error: Exception | None = None
        self.on_extract: Callable[[], None] = lambda: None

    def extract(self, parse_result: ParseResult) -> SymbolExtractionResult:
        self.parse_results.append(parse_result)
        self.on_extract()
        if self.error is not None:
            raise self.error
        self.result = self.inner.extract(parse_result)
        return self.result


class RecordingExtractRelationships:
    def __init__(self, inner: ExtractRelationships | None = None) -> None:
        self.inner = inner or ExtractRelationships(default_reference_extractors())
        self.calls: list[tuple[ParseResult, SymbolExtractionResult]] = []
        self.result: RelationshipExtractionResult | None = None
        self.error: Exception | None = None
        self.on_extract: Callable[[], None] = lambda: None

    def extract(
        self, parse_result: ParseResult, symbol_result: SymbolExtractionResult
    ) -> RelationshipExtractionResult:
        self.calls.append((parse_result, symbol_result))
        self.on_extract()
        if self.error is not None:
            raise self.error
        self.result = self.inner.extract(parse_result, symbol_result)
        return self.result


class RecordingGraphBuilder:
    def __init__(self, inner: GraphBuilder | None = None) -> None:
        self.inner = inner or GraphBuilder()
        self.calls: list[
            tuple[SymbolExtractionResult, RelationshipExtractionResult]
        ] = []
        self.result: GraphBuildResult | None = None
        self.error: Exception | None = None
        self.on_build: Callable[[], None] = lambda: None

    def build(
        self,
        symbols: SymbolExtractionResult,
        relationships: RelationshipExtractionResult,
    ) -> GraphBuildResult:
        self.calls.append((symbols, relationships))
        self.on_build()
        if self.error is not None:
            raise self.error
        self.result = self.inner.build(symbols, relationships)
        return self.result


class BuggyParser:
    def supports(self, file: DiscoveredFile) -> bool:
        return True

    def parse(self, file: DiscoveredFile, source: bytes) -> ParsedFile:
        raise RuntimeError("parser bug")


class RecordingWorkspaceFactory(TemporaryWorkspaceFactory):
    def __init__(self, root: Path) -> None:
        super().__init__(root=root)
        self.root = root
        self.owner_ids: list[UUID | None] = []

    def create(self, owner_id: UUID | None = None) -> TemporaryRepositoryWorkspace:
        self.owner_ids.append(owner_id)
        return super().create(owner_id)

    def entries(self) -> list[Path]:
        return list(self.root.iterdir()) if self.root.exists() else []


@dataclass
class Harness:
    transactions: FakeTransactions
    workspaces: RecordingWorkspaceFactory
    git: FakeGitClient
    commits: FakeCommitResolver
    discovery: RecordingDiscovery
    parse_files: RecordingParseFiles
    extract_symbols: RecordingExtractSymbols
    extract_relationships: RecordingExtractRelationships
    graph_builder: RecordingGraphBuilder
    repository: Repository
    other_repository: Repository
    job: AnalysisJob
    max_bytes: int = 10 * 1024 * 1024
    now: datetime = CREATED_AT + timedelta(minutes=1)

    def use_case(self) -> RunAnalysisJob:
        return RunAnalysisJob(
            self.transactions,
            self.workspaces,
            CloneRepository(self.git, max_bytes=self.max_bytes),
            self.commits,
            self.discovery,
            self.parse_files,
            self.extract_symbols,
            self.extract_relationships,
            self.graph_builder,
            clock=lambda: self.now,
        )

    def run(self, job_id: UUID | None = None) -> AnalysisJob | None:
        return self.use_case().run(job_id or self.job.id)

    def stored_job(self) -> AnalysisJob:
        return self.transactions.committed.jobs[self.job.id]

    def stored_repository(self, repository_id: UUID | None = None) -> Repository:
        return self.transactions.committed.repositories[
            repository_id or self.repository.id
        ]


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    repository = Repository(name="payments-api", remote_url=REMOTE_URL)
    other = Repository(
        name="ledger",
        remote_url="https://github.com/acme/ledger.git",
        status=RepositoryStatus.FAILED,
    )
    job = AnalysisJob(repository_id=repository.id, created_at=CREATED_AT)
    other_job = AnalysisJob(repository_id=other.id, created_at=CREATED_AT)
    transactions = FakeTransactions()
    transactions.committed = State(
        jobs={job.id: job, other_job.id: other_job},
        repositories={repository.id: repository, other.id: other},
    )
    return Harness(
        transactions=transactions,
        workspaces=RecordingWorkspaceFactory(tmp_path / "workspaces"),
        git=FakeGitClient(),
        commits=FakeCommitResolver(),
        discovery=RecordingDiscovery(),
        parse_files=RecordingParseFiles(),
        extract_symbols=RecordingExtractSymbols(),
        extract_relationships=RecordingExtractRelationships(),
        graph_builder=RecordingGraphBuilder(),
        repository=repository,
        other_repository=other,
        job=job,
    )


def assert_failed_safely(harness: Harness, code: str, message: str) -> None:
    job = harness.stored_job()
    assert job.status is AnalysisJobStatus.FAILED
    assert job.error_code == code
    assert job.error_message == message
    assert "ghs_secret" not in message
    assert "/tmp" not in message
    assert job.finished_at == harness.now
    assert harness.stored_repository().status is RepositoryStatus.PENDING
    assert harness.job.id not in harness.transactions.committed.graphs
    assert harness.workspaces.entries() == []
    assert harness.transactions.open_count == 0


class TestSuccessfulRun:
    def test_clones_records_commit_and_succeeds(self, harness: Harness) -> None:
        result = harness.run()

        job = harness.stored_job()
        assert result == job
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert job.stage is AnalysisStage.BUILDING_GRAPH
        assert job.attempt == 1
        assert job.commit_sha == COMMIT_SHA
        assert job.started_at == harness.now
        assert job.finished_at == harness.now
        assert job.error_code is None and job.error_message is None
        assert [url for url, _ in harness.git.calls] == [CANONICAL_URL]
        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert snapshot.analysis_job_id == harness.job.id
        assert harness.graph_builder.result is not None
        assert snapshot.graph == harness.graph_builder.result.graph

    def test_marks_only_its_repository_ready(self, harness: Harness) -> None:
        other_jobs_before = {
            job_id: job
            for job_id, job in harness.transactions.committed.jobs.items()
            if job_id != harness.job.id
        }

        harness.run()

        assert harness.stored_repository().status is RepositoryStatus.READY
        assert harness.stored_repository(harness.other_repository.id) == (
            harness.other_repository
        )
        for job_id, job in other_jobs_before.items():
            assert harness.transactions.committed.jobs[job_id] == job

    def test_uses_a_job_owned_workspace_and_removes_it(self, harness: Harness) -> None:
        harness.run()

        assert harness.workspaces.owner_ids == [harness.job.id]
        _, destination = harness.git.calls[0]
        assert destination.name == f"job-{harness.job.id}"
        assert harness.commits.paths == [destination]
        assert not destination.exists()
        assert harness.workspaces.entries() == []

    def test_workspace_remains_available_until_commit_resolution(
        self, harness: Harness
    ) -> None:
        observed: dict[str, object] = {}

        def inspect_workspace() -> None:
            _, destination = harness.git.calls[0]
            observed["clone_destination"] = destination
            observed["workspace_during_clone"] = destination.is_dir()

        harness.git.on_clone = inspect_workspace

        harness.run()

        destination = observed["clone_destination"]
        assert isinstance(destination, Path)
        assert observed["workspace_during_clone"] is True
        assert harness.commits.paths == [destination]
        assert harness.commits.workspace_existed == [True]
        assert harness.discovery.workspaces[0].path == destination
        assert harness.parse_files.calls[0][0].path == destination
        assert not destination.exists()

    def test_persists_running_state_before_cloning_without_open_transaction(
        self, harness: Harness
    ) -> None:
        observed: dict[str, object] = {}

        def inspect_state() -> None:
            observed["open_transactions"] = harness.transactions.open_count
            observed["committed_job"] = harness.stored_job()

        harness.git.on_clone = inspect_state

        harness.run()

        assert observed["open_transactions"] == 0
        running = observed["committed_job"]
        assert isinstance(running, AnalysisJob)
        assert running.status is AnalysisJobStatus.RUNNING
        assert running.stage is AnalysisStage.CLONING
        assert running.attempt == 1
        assert running.heartbeat_at == harness.now
        assert harness.transactions.commits == 9

    def test_finish_time_never_precedes_start_from_another_clock(
        self, harness: Harness
    ) -> None:
        harness.now = CREATED_AT - timedelta(minutes=5)

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert job.started_at == CREATED_AT
        assert job.finished_at == CREATED_AT


class TestClaiming:
    def test_second_execution_cannot_claim_the_same_job(self, harness: Harness) -> None:
        first = harness.run()

        second = harness.run()

        assert first is not None
        assert second is None
        assert len(harness.git.calls) == 1
        assert harness.stored_job() == first

    @pytest.mark.parametrize("status", ["running", "succeeded", "failed"])
    def test_non_queued_job_is_not_executed(
        self, harness: Harness, status: str
    ) -> None:
        job = harness.job.start(now=harness.now)
        if status == "succeeded":
            job = job.succeed(now=harness.now)
        elif status == "failed":
            job = job.fail(
                error_code="clone_failed", error_message="x", now=harness.now
            )
        harness.transactions.committed.jobs[job.id] = job

        assert harness.run() is None

        assert harness.git.calls == []
        assert harness.workspaces.owner_ids == []
        assert harness.stored_job() == job

    def test_missing_job_is_not_executed(self, harness: Harness) -> None:
        before = copy.deepcopy(harness.transactions.committed)

        assert harness.run(uuid4()) is None

        assert harness.git.calls == []
        assert harness.transactions.committed == before


class TestFailures:
    def test_missing_repository_fails_without_cloning(self, harness: Harness) -> None:
        del harness.transactions.committed.repositories[harness.repository.id]

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.FAILED
        assert job.error_code == "repository_not_found"
        assert job.error_message == "The repository is no longer registered."
        assert harness.git.calls == []
        assert harness.workspaces.owner_ids == []

    @pytest.mark.parametrize(
        ("error", "code", "message"),
        [
            (
                RemoteRepositoryNotFoundError(),
                "repository_not_accessible",
                "The repository was not found or is not publicly accessible.",
            ),
            (
                RepositoryCloneTimeoutError(),
                "clone_timeout",
                "Cloning the repository timed out.",
            ),
            (
                RepositoryCloneError(SECRET),
                "clone_failed",
                "Failed to clone the repository.",
            ),
            (
                RuntimeError(SECRET),
                "internal_error",
                "An internal error occurred while analysing the repository.",
            ),
        ],
        ids=["not-found-or-private", "timeout", "clone-error", "unexpected"],
    )
    def test_clone_failure_is_recorded_with_safe_details(
        self, harness: Harness, error: Exception, code: str, message: str
    ) -> None:
        harness.git.error = error

        harness.run()

        assert_failed_safely(harness, code, message)
        assert harness.stored_job().stage is AnalysisStage.CLONING
        assert harness.stored_job().commit_sha is None
        assert harness.discovery.workspaces == []
        assert harness.parse_files.calls == []
        assert harness.extract_symbols.parse_results == []
        assert harness.extract_relationships.calls == []
        assert harness.graph_builder.calls == []

    @pytest.mark.parametrize(
        "remote_url",
        ["https://gitlab.com/acme/payments-api.git", "/etc/passwd"],
    )
    def test_invalid_repository_url_fails_before_git(
        self, harness: Harness, remote_url: str
    ) -> None:
        harness.transactions.committed.repositories[harness.repository.id] = replace(
            harness.repository, remote_url=remote_url
        )

        harness.run()

        job = harness.stored_job()
        assert job.error_code == "invalid_repository_url"
        assert job.error_message == "The repository URL is invalid or not supported."
        assert harness.git.calls == []
        assert harness.workspaces.entries() == []

    def test_oversized_clone_fails(self, harness: Harness) -> None:
        harness.max_bytes = 4

        harness.run()

        assert_failed_safely(
            harness,
            "repository_too_large",
            "The repository exceeds the maximum supported size.",
        )
        assert harness.commits.paths == []

    def test_busy_workspace_fails(self, harness: Harness) -> None:
        harness.workspaces.create(harness.job.id)

        harness.run()

        job = harness.stored_job()
        assert job.error_code == "workspace_unavailable"
        assert harness.git.calls == []

    def test_exception_after_cloning_fails_and_cleans_up(
        self, harness: Harness
    ) -> None:
        harness.commits.error = RuntimeError(SECRET)

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert len(harness.git.calls) == 1
        assert harness.commits.workspace_existed == [True]

    def test_cleanup_failure_does_not_mask_clone_failure(
        self, harness: Harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness.git.error = RepositoryCloneError(SECRET)

        def failing_cleanup(self: TemporaryRepositoryWorkspace) -> None:
            raise OSError("disk unavailable")

        monkeypatch.setattr(TemporaryRepositoryWorkspace, "cleanup", failing_cleanup)

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.FAILED
        assert job.error_code == "clone_failed"
        assert job.error_message == "Failed to clone the repository."
        assert "disk unavailable" not in (job.error_message or "")

    def test_failure_while_saving_success_is_rolled_back_and_recorded(
        self, harness: Harness
    ) -> None:
        harness.transactions.fail_on_save = lambda job: (
            job.status is AnalysisJobStatus.SUCCEEDED
        )

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().commit_sha is None

    def test_error_recording_failure_propagates_instead_of_hiding(
        self, harness: Harness
    ) -> None:
        harness.git.error = RepositoryCloneTimeoutError()
        harness.transactions.fail_on_save = lambda job: (
            job.status is AnalysisJobStatus.FAILED
        )

        with pytest.raises(RuntimeError):
            harness.run()

        assert harness.stored_job().status is AnalysisJobStatus.RUNNING
        assert harness.workspaces.entries() == []


class TestDiscoveryAndParsing:
    def test_discovers_and_parses_in_the_job_workspace_before_cleanup(
        self, harness: Harness
    ) -> None:
        observed: dict[str, object] = {}

        def inspect_discovery(workspace: RepositoryWorkspace) -> None:
            observed["discovery_stage"] = harness.stored_job().stage
            observed["discovery_open_transactions"] = harness.transactions.open_count
            observed["discovery_workspace"] = workspace.path
            observed["discovery_workspace_alive"] = workspace.path.is_dir()
            observed["app_during_discovery"] = (workspace.path / "app.py").is_file()

        def inspect_parse(workspace: RepositoryWorkspace) -> None:
            observed["parse_stage"] = harness.stored_job().stage
            observed["parse_open_transactions"] = harness.transactions.open_count
            observed["parse_workspace"] = workspace.path
            observed["parse_workspace_alive"] = workspace.path.is_dir()

        harness.discovery.on_discover = inspect_discovery
        harness.parse_files.on_parse = inspect_parse

        harness.run()

        destination = harness.git.calls[0][1]
        assert observed["discovery_stage"] is AnalysisStage.DISCOVERING_FILES
        assert observed["parse_stage"] is AnalysisStage.PARSING
        assert observed["discovery_open_transactions"] == 0
        assert observed["parse_open_transactions"] == 0
        assert observed["discovery_workspace"] == destination
        assert observed["parse_workspace"] == destination
        assert observed["discovery_workspace_alive"] is True
        assert observed["parse_workspace_alive"] is True
        assert observed["app_during_discovery"] is True
        assert harness.discovery.result is not None
        assert harness.parse_files.result is not None
        assert harness.parse_files.calls[0][1] is harness.discovery.result
        assert [file.path for file in harness.discovery.result.files] == [
            "README.md",
            "app.py",
        ]
        assert [parsed.path for parsed in harness.parse_files.result.parsed] == [
            "app.py"
        ]
        assert [failure.path for failure in harness.parse_files.result.failures] == [
            "README.md"
        ]
        assert harness.stored_job().stage is AnalysisStage.BUILDING_GRAPH
        assert not destination.exists()

    def test_repository_without_supported_source_files_still_succeeds(
        self, harness: Harness
    ) -> None:
        def clone_docs(remote_url: str, destination: Path) -> None:
            harness.git.calls.append((remote_url, destination))
            (destination / "README.md").write_text("payments api\n", encoding="utf-8")

        harness.git.clone = clone_docs  # type: ignore[method-assign]

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert harness.discovery.result is not None
        assert [file.path for file in harness.discovery.result.files] == ["README.md"]
        assert harness.parse_files.result is not None
        assert harness.parse_files.result.parsed == ()
        assert [failure.path for failure in harness.parse_files.result.failures] == [
            "README.md"
        ]
        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert snapshot.graph.nodes == ()
        assert snapshot.graph.edges == ()

    def test_discovery_failure_fails_the_job_and_cleans_the_workspace(
        self, harness: Harness, caplog: pytest.LogCaptureFixture
    ) -> None:
        harness.discovery.error = FileDiscoveryError()

        with caplog.at_level(logging.WARNING):
            harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.FAILED
        assert job.stage is AnalysisStage.DISCOVERING_FILES
        assert job.error_code == "discovery_failed"
        assert job.error_message == "The repository files could not be discovered."
        assert harness.parse_files.calls == []
        assert harness.extract_symbols.parse_results == []
        assert harness.workspaces.entries() == []
        assert any(
            record.exc_info is not None
            and isinstance(record.exc_info[1], FileDiscoveryError)
            for record in caplog.records
        )

    def test_per_file_parse_failures_do_not_fail_the_job(
        self, harness: Harness
    ) -> None:
        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert harness.parse_files.result is not None
        assert harness.parse_files.result.failures
        assert harness.parse_files.result.parsed

    def test_unexpected_parsing_error_fails_the_job_and_cleans_the_workspace(
        self, harness: Harness
    ) -> None:
        harness.parse_files.inner = ParseFiles(BuggyParser())

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().stage is AnalysisStage.PARSING
        assert harness.discovery.result is not None
        assert harness.parse_files.result is None
        assert harness.extract_symbols.parse_results == []


class TestExtraction:
    def test_extracts_symbols_then_relationships_during_building_graph(
        self, harness: Harness
    ) -> None:
        observed: dict[str, object] = {}

        def inspect_symbols() -> None:
            observed["symbol_stage"] = harness.stored_job().stage
            observed["symbol_open_transactions"] = harness.transactions.open_count
            observed["parse_finished"] = harness.parse_files.result is not None

        def inspect_relationships() -> None:
            observed["relationship_stage"] = harness.stored_job().stage
            observed["relationship_open_transactions"] = harness.transactions.open_count
            observed["symbols_finished"] = harness.extract_symbols.result is not None

        harness.extract_symbols.on_extract = inspect_symbols
        harness.extract_relationships.on_extract = inspect_relationships

        harness.run()

        assert observed["parse_finished"] is True
        assert observed["symbols_finished"] is True
        assert observed["symbol_stage"] is AnalysisStage.BUILDING_GRAPH
        assert observed["relationship_stage"] is AnalysisStage.BUILDING_GRAPH
        assert observed["symbol_open_transactions"] == 0
        assert observed["relationship_open_transactions"] == 0
        assert harness.parse_files.result is not None
        assert harness.extract_symbols.result is not None
        assert harness.extract_symbols.parse_results == [harness.parse_files.result]
        assert harness.extract_relationships.calls == [
            (harness.parse_files.result, harness.extract_symbols.result)
        ]
        assert harness.extract_relationships.result is not None
        assert harness.extract_symbols.result.files
        assert harness.extract_relationships.result.relationships
        assert harness.stored_job().status is AnalysisJobStatus.SUCCEEDED
        assert harness.stored_job().stage is AnalysisStage.BUILDING_GRAPH
        assert harness.workspaces.entries() == []

    def test_extraction_diagnostics_do_not_fail_the_job(self, harness: Harness) -> None:
        harness.extract_symbols.inner = ExtractSymbols({})

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert harness.extract_symbols.result is not None
        assert harness.extract_symbols.result.failures
        assert harness.extract_relationships.result is not None

    def test_unexpected_symbol_extraction_error_fails_the_job(
        self, harness: Harness
    ) -> None:
        harness.extract_symbols.error = RuntimeError(SECRET)

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().stage is AnalysisStage.BUILDING_GRAPH
        assert harness.extract_relationships.calls == []
        assert harness.graph_builder.calls == []

    def test_unexpected_relationship_extraction_error_fails_the_job(
        self, harness: Harness
    ) -> None:
        harness.extract_relationships.error = RuntimeError(SECRET)

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().stage is AnalysisStage.BUILDING_GRAPH
        assert harness.extract_symbols.result is not None
        assert harness.extract_relationships.result is None
        assert harness.graph_builder.calls == []


class TestGraphConstruction:
    def test_builds_graph_from_exact_extraction_results(self, harness: Harness) -> None:
        observed: dict[str, object] = {}

        def inspect_build() -> None:
            observed["stage"] = harness.stored_job().stage
            observed["open_transactions"] = harness.transactions.open_count
            observed["relationships_finished"] = (
                harness.extract_relationships.result is not None
            )

        harness.graph_builder.on_build = inspect_build

        harness.run()

        assert observed["relationships_finished"] is True
        assert observed["stage"] is AnalysisStage.BUILDING_GRAPH
        assert observed["open_transactions"] == 0
        assert harness.extract_symbols.result is not None
        assert harness.extract_relationships.result is not None
        assert harness.graph_builder.calls == [
            (harness.extract_symbols.result, harness.extract_relationships.result)
        ]
        assert harness.graph_builder.calls[0][0] is harness.extract_symbols.result
        assert harness.graph_builder.calls[0][1] is harness.extract_relationships.result
        assert harness.graph_builder.result is not None
        assert harness.graph_builder.result.graph.nodes
        assert harness.stored_job().status is AnalysisJobStatus.SUCCEEDED

    def test_graph_construction_failure_fails_the_job_and_cleans_workspace(
        self, harness: Harness
    ) -> None:
        harness.graph_builder.error = RuntimeError(SECRET)

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().stage is AnalysisStage.BUILDING_GRAPH
        assert harness.extract_relationships.result is not None
        assert harness.graph_builder.result is None


class TestDiagnosticCollection:
    def test_collects_existing_stage_diagnostics_without_transforming_them(
        self, harness: Harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, object] = {}
        original = collect_stage_diagnostics

        def wrapper(
            symbols: SymbolExtractionResult,
            relationships: RelationshipExtractionResult,
            graph: GraphBuildResult,
        ) -> tuple[StageDiagnostic, ...]:
            captured["symbols"] = symbols
            captured["relationships"] = relationships
            captured["graph"] = graph
            result = original(symbols, relationships, graph)
            captured["result"] = result
            return result

        monkeypatch.setattr(
            "bugle.modules.analysis.application.run_analysis_job.collect_stage_diagnostics",
            wrapper,
        )

        harness.run()

        assert captured["symbols"] is harness.extract_symbols.result
        assert captured["relationships"] is harness.extract_relationships.result
        assert captured["graph"] is harness.graph_builder.result
        diagnostics = captured["result"]
        assert isinstance(diagnostics, tuple)
        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert snapshot.diagnostics == diagnostics
        success = harness.transactions.opened[-1]
        assert success.graphs.calls[0][2] is diagnostics

    def test_diagnostics_do_not_fail_the_job(self, harness: Harness) -> None:
        harness.extract_symbols.inner = ExtractSymbols({})

        harness.run()

        job = harness.stored_job()
        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert snapshot.diagnostics
        assert harness.stored_repository().status is RepositoryStatus.READY

    def test_diagnostic_collection_failure_fails_the_job_and_cleans_workspace(
        self, harness: Harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def failing_collect(*_args: object) -> tuple[StageDiagnostic, ...]:
            raise RuntimeError(SECRET)

        monkeypatch.setattr(
            "bugle.modules.analysis.application.run_analysis_job.collect_stage_diagnostics",
            failing_collect,
        )

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.graph_builder.result is not None
        assert harness.job.id not in harness.transactions.committed.graphs


class TestGraphPersistence:
    def test_saves_graph_and_diagnostics_on_the_success_unit_of_work(
        self, harness: Harness
    ) -> None:
        harness.run()

        success = harness.transactions.opened[-1]
        assert len(success.graphs.calls) == 1
        job_id, graph, diagnostics = success.graphs.calls[0]
        assert job_id == harness.job.id
        assert harness.graph_builder.result is not None
        assert graph is harness.graph_builder.result.graph
        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert snapshot.graph == graph
        assert snapshot.diagnostics == diagnostics
        assert harness.stored_job().status is AnalysisJobStatus.SUCCEEDED
        assert harness.stored_repository().status is RepositoryStatus.READY

    def test_empty_graph_is_persisted(self, harness: Harness) -> None:
        def clone_docs(remote_url: str, destination: Path) -> None:
            harness.git.calls.append((remote_url, destination))
            (destination / "README.md").write_text("payments api\n", encoding="utf-8")

        harness.git.clone = clone_docs  # type: ignore[method-assign]

        harness.run()

        snapshot = harness.transactions.committed.graphs[harness.job.id]
        assert harness.stored_job().status is AnalysisJobStatus.SUCCEEDED
        assert snapshot.graph.nodes == ()
        assert snapshot.graph.edges == ()

    def test_duplicate_snapshot_fails_the_job(self, harness: Harness) -> None:
        existing = GraphSnapshot(
            analysis_job_id=harness.job.id,
            graph=CodeGraph(),
            diagnostics=(),
        )
        harness.transactions.committed.graphs[harness.job.id] = existing

        harness.run()

        job = harness.stored_job()
        assert job.status is AnalysisJobStatus.FAILED
        assert job.error_code == "internal_error"
        assert job.error_message == (
            "An internal error occurred while analysing the repository."
        )
        assert job.commit_sha is None
        assert harness.stored_repository().status is RepositoryStatus.PENDING
        assert harness.transactions.committed.graphs[harness.job.id] == existing
        assert harness.workspaces.entries() == []
        assert harness.transactions.open_count == 0

    def test_graph_persistence_failure_rolls_back_success(
        self, harness: Harness
    ) -> None:
        harness.transactions.fail_graph_save = RuntimeError(SECRET)

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().commit_sha is None
        assert harness.job.id not in harness.transactions.committed.graphs
        persist = harness.transactions.opened[-2]
        assert persist.graphs.calls

    def test_repository_update_failure_rolls_back_graph_and_success(
        self, harness: Harness
    ) -> None:
        harness.transactions.fail_repository_save = True

        harness.run()

        assert_failed_safely(
            harness,
            "internal_error",
            "An internal error occurred while analysing the repository.",
        )
        assert harness.stored_job().status is AnalysisJobStatus.FAILED
        assert harness.stored_job().commit_sha is None
        assert harness.job.id not in harness.transactions.committed.graphs
        persist = harness.transactions.opened[-2]
        assert persist.graphs.calls
        assert persist.jobs.get_by_id(harness.job.id) is not None

    def test_failure_status_is_recorded_in_a_later_transaction(
        self, harness: Harness
    ) -> None:
        harness.transactions.fail_graph_save = GraphSnapshotExistsError(harness.job.id)

        harness.run()

        assert harness.stored_job().status is AnalysisJobStatus.FAILED
        persist, failure = harness.transactions.opened[-2:]
        assert persist.graphs.calls
        assert persist is not failure
        assert failure.jobs.get_by_id(harness.job.id) is not None
        failed = failure.jobs.get_by_id(harness.job.id)
        assert failed is not None
        assert failed.status is AnalysisJobStatus.FAILED

    def test_graph_persistence_failure_still_cleans_the_workspace(
        self, harness: Harness
    ) -> None:
        harness.transactions.fail_graph_save = RuntimeError(SECRET)

        harness.run()

        assert harness.workspaces.entries() == []
        assert harness.stored_repository().status is RepositoryStatus.PENDING


class TestHeartbeats:
    def test_claim_initializes_the_first_heartbeat(self, harness: Harness) -> None:
        observed: dict[str, object] = {}

        def inspect_clone() -> None:
            observed["open_transactions"] = harness.transactions.open_count
            observed["job"] = harness.stored_job()

        harness.git.on_clone = inspect_clone

        harness.run()

        running = observed["job"]
        assert observed["open_transactions"] == 0
        assert isinstance(running, AnalysisJob)
        assert running.status is AnalysisJobStatus.RUNNING
        assert running.stage is AnalysisStage.CLONING
        assert running.heartbeat_at == harness.now
        assert running.started_at == harness.now

    def test_stage_transitions_refresh_heartbeat(self, harness: Harness) -> None:
        observed: dict[str, AnalysisJob] = {}

        def advance() -> None:
            harness.now = harness.now + timedelta(seconds=1)

        def inspect_discovery(_workspace: RepositoryWorkspace) -> None:
            observed["discovery"] = harness.stored_job()
            advance()

        def inspect_parse(_workspace: RepositoryWorkspace) -> None:
            observed["parse"] = harness.stored_job()
            advance()

        harness.discovery.on_discover = inspect_discovery
        harness.parse_files.on_parse = inspect_parse

        harness.run()

        discovery = observed["discovery"]
        parsing = observed["parse"]
        assert discovery.stage is AnalysisStage.DISCOVERING_FILES
        assert parsing.stage is AnalysisStage.PARSING
        assert discovery.heartbeat_at is not None
        assert parsing.heartbeat_at is not None
        assert parsing.heartbeat_at > discovery.heartbeat_at
        succeeded = harness.stored_job()
        assert succeeded.stage is AnalysisStage.BUILDING_GRAPH
        assert succeeded.heartbeat_at is not None
        assert succeeded.heartbeat_at >= parsing.heartbeat_at

    def test_explicit_heartbeat_refreshes_without_changing_stage(
        self, harness: Harness
    ) -> None:
        observed: dict[str, AnalysisJob] = {}

        def inspect_symbols() -> None:
            observed["during_symbols"] = harness.stored_job()
            harness.now = harness.now + timedelta(seconds=1)

        def inspect_relationships() -> None:
            observed["during_relationships"] = harness.stored_job()

        harness.extract_symbols.on_extract = inspect_symbols
        harness.extract_relationships.on_extract = inspect_relationships

        harness.run()

        during_symbols = observed["during_symbols"]
        during_relationships = observed["during_relationships"]
        assert during_symbols.stage is AnalysisStage.BUILDING_GRAPH
        assert during_relationships.stage is AnalysisStage.BUILDING_GRAPH
        assert during_symbols.heartbeat_at is not None
        assert during_relationships.heartbeat_at is not None
        assert during_relationships.heartbeat_at > during_symbols.heartbeat_at
        assert during_relationships.status is AnalysisJobStatus.RUNNING
        assert during_relationships.attempt == during_symbols.attempt
        assert during_relationships.started_at == during_symbols.started_at

    def test_heartbeat_during_clone_and_parsing_holds_no_transaction(
        self, harness: Harness
    ) -> None:
        observed: dict[str, object] = {}

        def inspect_clone() -> None:
            observed["clone_open"] = harness.transactions.open_count

        def inspect_parse(_workspace: RepositoryWorkspace) -> None:
            observed["parse_open"] = harness.transactions.open_count

        harness.git.on_clone = inspect_clone
        harness.parse_files.on_parse = inspect_parse

        harness.run()

        assert observed["clone_open"] == 0
        assert observed["parse_open"] == 0
        assert harness.transactions.open_count == 0
        assert harness.stored_job().status is AnalysisJobStatus.SUCCEEDED
        assert harness.job.id in harness.transactions.committed.graphs

    def test_stage_transition_after_recovery_does_not_resurrect_the_job(
        self, harness: Harness
    ) -> None:
        def recover_during_clone() -> None:
            current = harness.stored_job()
            harness.transactions.committed.jobs[current.id] = current.fail(
                error_code="worker_lost",
                error_message="The analysis worker stopped responding.",
                now=harness.now,
            )

        harness.git.on_clone = recover_during_clone

        result = harness.run()

        stored = harness.stored_job()
        assert stored.status is AnalysisJobStatus.FAILED
        assert stored.stage is AnalysisStage.CLONING
        assert stored.error_code == "worker_lost"
        assert result is not None
        assert result.status is AnalysisJobStatus.FAILED

    def test_success_after_recovery_does_not_persist_a_graph(
        self, harness: Harness
    ) -> None:
        def recover_before_success() -> None:
            current = harness.stored_job()
            harness.transactions.committed.jobs[current.id] = current.fail(
                error_code="worker_lost",
                error_message="The analysis worker stopped responding.",
                now=harness.now,
            )

        harness.graph_builder.on_build = recover_before_success

        result = harness.run()

        stored = harness.stored_job()
        assert stored.status is AnalysisJobStatus.FAILED
        assert stored.error_code == "worker_lost"
        assert result is not None
        assert result.status is AnalysisJobStatus.FAILED
        assert harness.job.id not in harness.transactions.committed.graphs
        assert harness.stored_repository().status is RepositoryStatus.PENDING

    def test_later_heartbeats_stop_when_the_job_is_no_longer_running(
        self, harness: Harness
    ) -> None:
        heartbeat_calls = {"count": 0}

        def fail_during_symbols() -> None:
            current = harness.stored_job()
            harness.transactions.committed.jobs[current.id] = current.fail(
                error_code="clone_failed",
                error_message="Stopped.",
                now=harness.now,
            )

        real_heartbeat = InMemoryJobs.heartbeat

        def counting_heartbeat(
            self: InMemoryJobs, job_id: UUID, *, now: datetime
        ) -> bool:
            heartbeat_calls["count"] += 1
            return real_heartbeat(self, job_id, now=now)

        harness.extract_symbols.on_extract = fail_during_symbols
        InMemoryJobs.heartbeat = counting_heartbeat  # type: ignore[method-assign]
        try:
            result = harness.run()
        finally:
            InMemoryJobs.heartbeat = real_heartbeat  # type: ignore[method-assign]

        stored = harness.stored_job()
        assert stored.status is AnalysisJobStatus.FAILED
        assert stored.error_code == "clone_failed"
        assert result is not None
        assert result.status is AnalysisJobStatus.FAILED
        # Post-clone heartbeat still ran; later heartbeats stop after the miss.
        assert heartbeat_calls["count"] == 2


def test_production_wiring_builds_without_touching_the_database(
    tmp_path: Path,
) -> None:
    settings = Settings(clone_workspace_root=tmp_path, clone_timeout_seconds=7)

    assert isinstance(build_run_analysis_job(settings), RunAnalysisJob)
    assert list(tmp_path.iterdir()) == []
