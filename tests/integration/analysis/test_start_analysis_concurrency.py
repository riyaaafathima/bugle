import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.application import StartAnalysis, StartAnalysisResult
from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure import (
    AnalysisJobModel,
    SqlAlchemyAnalysisJobStore,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)

LOCK_WAIT_TIMEOUT_SECONDS = 5


def _start_analysis(session: Session) -> StartAnalysis:
    return StartAnalysis(
        SqlAlchemyRepositoryStore(session), SqlAlchemyAnalysisJobStore(session)
    )


def _job_count(session: Session, repository_id: UUID) -> int:
    return session.scalar(
        select(func.count())
        .select_from(AnalysisJobModel)
        .where(AnalysisJobModel.repository_id == repository_id)
    )


class StaleActiveLookupStore(SqlAlchemyAnalysisJobStore):
    """Misses the active job once, as a request that read before a rival commit."""

    def __init__(self, session: Session) -> None:
        super().__init__(session)
        self._stale_reads_left = 1

    def get_active_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        if self._stale_reads_left:
            self._stale_reads_left -= 1
            return None
        return super().get_active_by_repository_id(repository_id)


def test_conflict_in_one_session_returns_existing_job_and_keeps_session_usable(
    db_session: Session,
) -> None:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(db_session).save(repository)
    existing = AnalysisJob(repository_id=repository.id)
    SqlAlchemyAnalysisJobStore(db_session).save(existing)
    use_case = StartAnalysis(
        SqlAlchemyRepositoryStore(db_session), StaleActiveLookupStore(db_session)
    )

    result = use_case.start(repository.id)

    assert result == StartAnalysisResult(job=existing, created=False)
    assert _job_count(db_session, repository.id) == 1
    db_session.commit()
    assert _job_count(db_session, repository.id) == 1


@pytest.mark.parametrize(
    "first_request_commits",
    [True, False],
    ids=["first-commits", "first-rolls-back"],
)
def test_concurrent_requests_on_separate_connections_create_one_active_job(
    database_engine: Engine, first_request_commits: bool
) -> None:
    session_factory = get_session_factory()
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    with session_factory() as setup:
        SqlAlchemyRepositoryStore(setup).save(repository)
        setup.commit()

    first = session_factory()
    second = session_factory()
    try:
        first_result = _start_analysis(first).start(repository.id)
        assert first_result.created is True

        second.execute(text("SET LOCAL lock_timeout = '10s'"))
        second_pid = second.scalar(text("SELECT pg_backend_pid()"))

        def run_second_request() -> StartAnalysisResult:
            result = _start_analysis(second).start(repository.id)
            second.commit()
            return result

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(run_second_request)
            try:
                assert _wait_until_blocked_on_lock(database_engine, second_pid), (
                    "second request never blocked on the active-job index"
                )
            finally:
                if first_request_commits:
                    first.commit()
                else:
                    first.rollback()
            second_result = future.result(timeout=15)

        if first_request_commits:
            assert second_result.created is False
            assert second_result.job == first_result.job
        else:
            assert second_result.created is True
            assert second_result.job.id != first_result.job.id

        with session_factory() as check:
            assert _job_count(check, repository.id) == 1
            active = SqlAlchemyAnalysisJobStore(check).get_active_by_repository_id(
                repository.id
            )
            assert active == second_result.job
    finally:
        first.rollback()
        second.rollback()
        first.close()
        second.close()
        with session_factory() as cleanup:
            cleanup.execute(
                delete(RepositoryModel).where(RepositoryModel.id == repository.id)
            )
            cleanup.commit()


def _wait_until_blocked_on_lock(engine: Engine, pid: int) -> bool:
    deadline = time.monotonic() + LOCK_WAIT_TIMEOUT_SECONDS
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            wait_event_type = connection.scalar(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"),
                {"pid": pid},
            )
            connection.rollback()
            if wait_event_type == "Lock":
                return True
            time.sleep(0.02)
    return False
