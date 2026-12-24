from uuid import UUID

from bugle.modules.analysis.application.analysis_job_store import AnalysisJobStore
from bugle.modules.analysis.application.exceptions import AnalysisJobNotFoundError
from bugle.modules.analysis.domain import AnalysisJob


class GetAnalysisJob:
    """Retrieve a single analysis job by its identifier."""

    def __init__(self, store: AnalysisJobStore) -> None:
        self._store = store

    def get(self, job_id: UUID) -> AnalysisJob:
        job = self._store.get_by_id(job_id)
        if job is None:
            raise AnalysisJobNotFoundError(job_id)
        return job
