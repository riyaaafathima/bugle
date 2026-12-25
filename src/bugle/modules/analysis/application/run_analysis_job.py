import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import UUID

from bugle.modules.analysis.application.failures import (
    INTERNAL_ERROR,
    JobFailure,
    classify_failure,
)
from bugle.modules.analysis.application.unit_of_work import AnalysisUnitOfWorkFactory
from bugle.modules.analysis.domain import (
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStage,
)
from bugle.modules.code_intelligence.application.build_graph import (
    GraphBuilder,
    GraphBuildResult,
)
from bugle.modules.code_intelligence.application.extract_relationships import (
    ExtractRelationships,
)
from bugle.modules.code_intelligence.application.extract_symbols import ExtractSymbols
from bugle.modules.code_intelligence.application.file_discovery import FileDiscovery
from bugle.modules.code_intelligence.application.parse_files import ParseFiles
from bugle.modules.code_intelligence.application.parsing import ParseResult
from bugle.modules.code_intelligence.application.references import (
    RelationshipExtractionResult,
)
from bugle.modules.code_intelligence.application.stage_diagnostics import (
    StageDiagnostic,
    collect_stage_diagnostics,
)
from bugle.modules.code_intelligence.application.symbol_extraction import (
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import DiscoveryResult
from bugle.modules.repository.application import (
    CloneRepository,
    CommitResolver,
    RepositoryNotFoundError,
    WorkspaceFactory,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class AnalysisExecution:
    """In-memory outcome of the analysis pipeline before persistence."""

    commit_sha: str
    discovery: DiscoveryResult
    parse_result: ParseResult
    symbols: SymbolExtractionResult
    relationships: RelationshipExtractionResult
    graph: GraphBuildResult
    diagnostics: tuple[StageDiagnostic, ...]


class RunAnalysisJob:
    """Execute one queued analysis job through graph persistence.

    Every database step is its own short transaction; none is open while the
    repository is cloned, discovered, parsed, extracted or built into a graph.
    Graph persistence, job success and repository readiness share one
    transaction. The runner owns the workspace for the whole analysis execution
    scope and removes it when that scope ends, whether it succeeds or fails.
    """

    def __init__(
        self,
        transactions: AnalysisUnitOfWorkFactory,
        workspaces: WorkspaceFactory,
        clone_repository: CloneRepository,
        commits: CommitResolver,
        discovery: FileDiscovery,
        parse_files: ParseFiles,
        extract_symbols: ExtractSymbols,
        extract_relationships: ExtractRelationships,
        graph_builder: GraphBuilder,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._transactions = transactions
        self._workspaces = workspaces
        self._clone_repository = clone_repository
        self._commits = commits
        self._discovery = discovery
        self._parse_files = parse_files
        self._extract_symbols = extract_symbols
        self._extract_relationships = extract_relationships
        self._graph_builder = graph_builder
        self._clock = clock
        self._heartbeats_enabled = True

    def run(self, job_id: UUID) -> AnalysisJob | None:
        """Return the job's final state, or None if it was not claimable."""
        claimed = self._claim(job_id)
        if claimed is None:
            logger.info("Analysis job %s was not claimable; skipping", job_id)
            return None
        job, repository = claimed
        self._heartbeats_enabled = True

        try:
            if repository is None:
                raise RepositoryNotFoundError(job.repository_id)
            execution = self._execute(job, repository)
            return self._succeed(job, execution)
        except Exception as exc:
            failure = classify_failure(exc)
            if failure is INTERNAL_ERROR:
                logger.exception("Analysis job %s failed unexpectedly", job.id)
            else:
                logger.warning(
                    "Analysis job %s failed: %s", job.id, failure.code, exc_info=True
                )
            return self._fail(job, failure)

    def _claim(self, job_id: UUID) -> tuple[AnalysisJob, Repository | None] | None:
        with self._transactions() as uow:
            if not uow.jobs.claim(job_id, now=self._clock()):
                return None
            job = uow.jobs.get_by_id(job_id)
            if job is None:
                return None
            return job, uow.repositories.get_by_id(job.repository_id)

    def _execute(self, job: AnalysisJob, repository: Repository) -> AnalysisExecution:
        with self._workspaces.create(job.id) as workspace:
            cloned = self._clone_repository.clone(repository.remote_url, workspace)
            commit_sha = self._commits.resolve_head(cloned.workspace_path)
            self._heartbeat(job)
            self._enter_stage(job, AnalysisStage.DISCOVERING_FILES)
            discovery = self._discovery.discover(workspace)
            self._enter_stage(job, AnalysisStage.PARSING)
            parse_result = self._parse_files.parse(workspace, discovery)
            self._enter_stage(job, AnalysisStage.BUILDING_GRAPH)
            symbols = self._extract_symbols.extract(parse_result)
            self._heartbeat(job)
            relationships = self._extract_relationships.extract(parse_result, symbols)
            self._heartbeat(job)
            graph = self._graph_builder.build(symbols, relationships)
            diagnostics = collect_stage_diagnostics(symbols, relationships, graph)
            self._heartbeat(job)
            return AnalysisExecution(
                commit_sha=commit_sha,
                discovery=discovery,
                parse_result=parse_result,
                symbols=symbols,
                relationships=relationships,
                graph=graph,
                diagnostics=diagnostics,
            )

    def _heartbeat(self, job: AnalysisJob) -> bool:
        """Commit a short heartbeat update outside pipeline work."""
        if not self._heartbeats_enabled:
            return False
        with self._transactions() as uow:
            updated = uow.jobs.heartbeat(job.id, now=self._clock())
        if not updated:
            self._heartbeats_enabled = False
            logger.info(
                "Analysis job %s is no longer running; stopping heartbeat updates",
                job.id,
            )
        return updated

    def _enter_stage(self, job: AnalysisJob, stage: AnalysisStage) -> None:
        with self._transactions() as uow:
            current = uow.jobs.get_by_id(job.id)
            if current is None or current.status is not AnalysisJobStatus.RUNNING:
                raise RuntimeError(f"Analysis job {job.id} is no longer running.")
            uow.jobs.save(current.enter_stage(stage, now=self._clock()))

    def _succeed(
        self, job: AnalysisJob, execution: AnalysisExecution
    ) -> AnalysisJob | None:
        with self._transactions() as uow:
            current = uow.jobs.get_by_id(job.id)
            if current is None or current.status is not AnalysisJobStatus.RUNNING:
                return current
            uow.graphs.save(job.id, execution.graph.graph, execution.diagnostics)
            completed = current.record_commit(execution.commit_sha).succeed(
                now=self._finish_time(current)
            )
            uow.jobs.save(completed)
            repository = uow.repositories.get_by_id(current.repository_id)
            if repository is not None:
                uow.repositories.save(
                    replace(repository, status=RepositoryStatus.READY)
                )
            return completed

    def _fail(self, job: AnalysisJob, failure: JobFailure) -> AnalysisJob | None:
        with self._transactions() as uow:
            current = uow.jobs.get_by_id(job.id)
            if current is None or not current.is_active:
                return current
            failed = current.fail(
                error_code=failure.code,
                error_message=failure.message,
                now=self._finish_time(current),
            )
            uow.jobs.save(failed)
            return failed

    def _finish_time(self, job: AnalysisJob) -> datetime:
        # started_at may come from another clock (the API's or the database's).
        return max(self._clock(), job.started_at or job.created_at)
