from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.application import (
    ActiveAnalysisJobExistsError,
    StartAnalysis,
)
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus
from bugle.modules.repository.application import RepositoryNotFoundError
from bugle.modules.repository.domain import Repository


class InMemoryRepositoryStore:
    def __init__(self, *repositories: Repository) -> None:
        self._by_id = {repository.id: repository for repository in repositories}

    def save(self, repository: Repository) -> None:
        self._by_id[repository.id] = repository

    def get_by_id(self, repository_id: UUID) -> Repository | None:
        return self._by_id.get(repository_id)

    def get_by_remote_url(self, remote_url: str) -> Repository | None:
        return next(
            (r for r in self._by_id.values() if r.remote_url == remote_url), None
        )


class InMemoryAnalysisJobStore:
    """Enforces one active job per repository, like the partial unique index."""

    def __init__(self, *jobs: AnalysisJob) -> None:
        self.jobs = {job.id: job for job in jobs}
        self.save_calls = 0

    def save(self, job: AnalysisJob) -> None:
        self.save_calls += 1
        if job.status.is_active and any(
            other.id != job.id
            and other.repository_id == job.repository_id
            and other.status.is_active
            for other in self.jobs.values()
        ):
            raise ActiveAnalysisJobExistsError(job.repository_id)
        self.jobs[job.id] = job

    def get_by_id(self, job_id: UUID) -> AnalysisJob | None:
        return self.jobs.get(job_id)

    def get_active_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        return next(
            (
                job
                for job in self.jobs.values()
                if job.repository_id == repository_id and job.status.is_active
            ),
            None,
        )

    def get_latest_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        jobs = [j for j in self.jobs.values() if j.repository_id == repository_id]
        return max(jobs, key=lambda j: j.created_at, default=None)


class RaceLosingJobStore(InMemoryAnalysisJobStore):
    """A concurrent request commits ``winner`` just before our first insert."""

    def __init__(self, winner: AnalysisJob, *, winner_finishes: bool = False) -> None:
        super().__init__()
        self._winner: AnalysisJob | None = winner
        self._winner_finishes = winner_finishes

    def save(self, job: AnalysisJob) -> None:
        if self._winner is not None:
            winner, self._winner = self._winner, None
            self.jobs[winner.id] = winner
            try:
                super().save(job)
            finally:
                if self._winner_finishes:
                    self.jobs[winner.id] = winner.start().succeed()
            return
        super().save(job)


class AlwaysConflictingJobStore(InMemoryAnalysisJobStore):
    def save(self, job: AnalysisJob) -> None:
        self.save_calls += 1
        raise ActiveAnalysisJobExistsError(job.repository_id)


class BrokenJobStore(InMemoryAnalysisJobStore):
    def save(self, job: AnalysisJob) -> None:
        self.save_calls += 1
        raise RuntimeError("database unavailable")


@pytest.fixture
def repository() -> Repository:
    return Repository(
        name="payments-api", remote_url="https://github.com/acme/payments-api.git"
    )


def make_use_case(
    repository: Repository, jobs: InMemoryAnalysisJobStore
) -> StartAnalysis:
    return StartAnalysis(InMemoryRepositoryStore(repository), jobs)


def test_creates_and_saves_a_queued_job(repository: Repository) -> None:
    jobs = InMemoryAnalysisJobStore()

    result = make_use_case(repository, jobs).start(repository.id)

    assert result.created is True
    assert result.job.repository_id == repository.id
    assert result.job.status is AnalysisJobStatus.QUEUED
    assert result.job.stage is None
    assert result.job.attempt == 0
    assert jobs.jobs == {result.job.id: result.job}


@pytest.mark.parametrize("running", [False, True], ids=["queued", "running"])
def test_reuses_the_active_job(repository: Repository, running: bool) -> None:
    active = AnalysisJob(repository_id=repository.id)
    if running:
        active = active.start()
    jobs = InMemoryAnalysisJobStore(active)

    result = make_use_case(repository, jobs).start(repository.id)

    assert result.created is False
    assert result.job == active
    assert jobs.save_calls == 0
    assert len(jobs.jobs) == 1


def test_repeated_calls_never_create_a_second_job(repository: Repository) -> None:
    jobs = InMemoryAnalysisJobStore()
    use_case = make_use_case(repository, jobs)

    first = use_case.start(repository.id)
    second = use_case.start(repository.id)

    assert first.created is True
    assert second.created is False
    assert second.job.id == first.job.id
    assert len(jobs.jobs) == 1


def test_finished_jobs_do_not_block_a_new_one(repository: Repository) -> None:
    finished = AnalysisJob(repository_id=repository.id).start().succeed()
    jobs = InMemoryAnalysisJobStore(finished)

    result = make_use_case(repository, jobs).start(repository.id)

    assert result.created is True
    assert result.job.id != finished.id
    assert len(jobs.jobs) == 2


def test_raises_not_found_for_missing_repository(repository: Repository) -> None:
    jobs = InMemoryAnalysisJobStore()
    missing_id = uuid4()

    with pytest.raises(RepositoryNotFoundError) as exc_info:
        make_use_case(repository, jobs).start(missing_id)

    assert exc_info.value.repository_id == missing_id
    assert jobs.save_calls == 0


class TestConcurrentConflict:
    def test_returns_the_job_that_won_the_race(self, repository: Repository) -> None:
        winner = AnalysisJob(repository_id=repository.id)
        jobs = RaceLosingJobStore(winner)

        result = make_use_case(repository, jobs).start(repository.id)

        assert result.created is False
        assert result.job == winner
        assert list(jobs.jobs) == [winner.id]

    def test_queues_again_if_the_winner_already_finished(
        self, repository: Repository
    ) -> None:
        winner = AnalysisJob(repository_id=repository.id)
        jobs = RaceLosingJobStore(winner, winner_finishes=True)

        result = make_use_case(repository, jobs).start(repository.id)

        assert result.created is True
        assert result.job.id != winner.id
        assert len(jobs.jobs) == 2

    def test_gives_up_after_repeated_conflicts(self, repository: Repository) -> None:
        jobs = AlwaysConflictingJobStore()

        with pytest.raises(ActiveAnalysisJobExistsError):
            make_use_case(repository, jobs).start(repository.id)

        assert jobs.save_calls == 3

    def test_does_not_swallow_unrelated_errors(self, repository: Repository) -> None:
        jobs = BrokenJobStore()

        with pytest.raises(RuntimeError, match="database unavailable"):
            make_use_case(repository, jobs).start(repository.id)

        assert jobs.save_calls == 1
