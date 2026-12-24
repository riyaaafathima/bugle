from dataclasses import dataclass
from uuid import UUID

from bugle.modules.analysis.application.analysis_job_store import AnalysisJobStore
from bugle.modules.analysis.application.exceptions import ActiveAnalysisJobExistsError
from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.repository.application import (
    RepositoryNotFoundError,
    RepositoryStore,
)

MAX_START_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class StartAnalysisResult:
    job: AnalysisJob
    created: bool


class StartAnalysis:
    """Queue an analysis for a repository, reusing its active job if it has one.

    Does not commit; the caller owns the transaction.
    """

    def __init__(self, repositories: RepositoryStore, jobs: AnalysisJobStore) -> None:
        self._repositories = repositories
        self._jobs = jobs

    def start(self, repository_id: UUID) -> StartAnalysisResult:
        if self._repositories.get_by_id(repository_id) is None:
            raise RepositoryNotFoundError(repository_id)

        for _ in range(MAX_START_ATTEMPTS):
            active = self._jobs.get_active_by_repository_id(repository_id)
            if active is not None:
                return StartAnalysisResult(job=active, created=False)

            job = AnalysisJob(repository_id=repository_id)
            try:
                self._jobs.save(job)
            except ActiveAnalysisJobExistsError as conflict:
                # A concurrent request queued a job first. Loop to return it;
                # if it finished in the meantime, the next pass queues afresh.
                last_conflict = conflict
                continue
            return StartAnalysisResult(job=job, created=True)

        raise last_conflict
