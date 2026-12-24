from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.application import (
    AnalysisJobNotFoundError,
    GetAnalysisJob,
)
from bugle.modules.analysis.domain import AnalysisJob


class InMemoryJobLookup:
    def __init__(self, *jobs: AnalysisJob) -> None:
        self._by_id = {job.id: job for job in jobs}

    def get_by_id(self, job_id: UUID) -> AnalysisJob | None:
        return self._by_id.get(job_id)


def test_get_returns_existing_job() -> None:
    job = AnalysisJob(repository_id=uuid4())

    assert GetAnalysisJob(InMemoryJobLookup(job)).get(job.id) is job


def test_get_raises_not_found_for_missing_job() -> None:
    missing_id = uuid4()

    with pytest.raises(AnalysisJobNotFoundError) as exc_info:
        GetAnalysisJob(InMemoryJobLookup()).get(missing_id)

    assert exc_info.value.job_id == missing_id
    assert str(exc_info.value) == f"Analysis job {missing_id} was not found."
