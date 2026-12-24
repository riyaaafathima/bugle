import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, text
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.domain import (
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStage,
)
from bugle.modules.analysis.infrastructure import SqlAlchemyAnalysisJobStore
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
NOW = CREATED_AT + timedelta(minutes=2)


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyAnalysisJobStore:
    return SqlAlchemyAnalysisJobStore(db_session)


@pytest.fixture
def queued_job(db_session: Session, store: SqlAlchemyAnalysisJobStore) -> AnalysisJob:
    job = AnalysisJob(
        repository_id=_create_repository(db_session), created_at=CREATED_AT
    )
    store.save(job)
    return job


def test_claim_moves_queued_job_to_running(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, queued_job: AnalysisJob
) -> None:
    assert store.claim(queued_job.id, now=NOW) is True

    db_session.expunge_all()
    claimed = store.get_by_id(queued_job.id)
    assert claimed is not None
    assert claimed.status is AnalysisJobStatus.RUNNING
    assert claimed.stage is AnalysisStage.CLONING
    assert claimed.attempt == 1
    assert claimed.started_at == NOW
    assert claimed.heartbeat_at == NOW
    assert claimed.finished_at is None
    assert claimed == queued_job.start(now=NOW)


def test_claim_refreshes_a_job_already_loaded_in_the_session(
    store: SqlAlchemyAnalysisJobStore, queued_job: AnalysisJob
) -> None:
    assert store.get_by_id(queued_job.id) == queued_job

    store.claim(queued_job.id, now=NOW)

    claimed = store.get_by_id(queued_job.id)
    assert claimed is not None
    assert claimed.status is AnalysisJobStatus.RUNNING


def test_second_claim_is_refused(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, queued_job: AnalysisJob
) -> None:
    assert store.claim(queued_job.id, now=NOW) is True

    assert store.claim(queued_job.id, now=NOW + timedelta(minutes=1)) is False

    db_session.expunge_all()
    claimed = store.get_by_id(queued_job.id)
    assert claimed is not None
    assert claimed.attempt == 1
    assert claimed.started_at == NOW


@pytest.mark.parametrize("status", ["running", "succeeded", "failed"])
def test_non_queued_job_is_not_claimed(
    store: SqlAlchemyAnalysisJobStore,
    db_session: Session,
    queued_job: AnalysisJob,
    status: str,
) -> None:
    job = queued_job.start(now=NOW)
    if status == "succeeded":
        job = job.succeed(now=NOW)
    elif status == "failed":
        job = job.fail(error_code="clone_failed", error_message="Failed.", now=NOW)
    store.save(job)

    assert store.claim(job.id, now=NOW + timedelta(minutes=1)) is False

    db_session.expunge_all()
    assert store.get_by_id(job.id) == job


def test_missing_job_is_not_claimed(store: SqlAlchemyAnalysisJobStore) -> None:
    assert store.claim(uuid4(), now=NOW) is False


def test_claim_leaves_other_jobs_untouched(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, queued_job: AnalysisJob
) -> None:
    other = AnalysisJob(repository_id=_create_repository(db_session))
    store.save(other)

    store.claim(queued_job.id, now=NOW)

    db_session.expunge_all()
    assert store.get_by_id(other.id) == other


def test_started_at_never_precedes_created_at(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, queued_job: AnalysisJob
) -> None:
    assert store.claim(queued_job.id, now=CREATED_AT - timedelta(hours=1)) is True

    db_session.expunge_all()
    claimed = store.get_by_id(queued_job.id)
    assert claimed is not None
    assert claimed.started_at == CREATED_AT
    assert claimed.heartbeat_at == CREATED_AT


def test_concurrent_claims_on_separate_connections_have_one_winner(
    database_engine: Engine,
) -> None:
    session_factory = get_session_factory()
    with session_factory() as setup:
        repository_id = _create_repository(setup)
        job = AnalysisJob(repository_id=repository_id)
        SqlAlchemyAnalysisJobStore(setup).save(job)
        setup.commit()

    first = session_factory()
    second = session_factory()
    try:
        assert SqlAlchemyAnalysisJobStore(first).claim(job.id, now=NOW) is True
        second.execute(text("SET LOCAL lock_timeout = '10s'"))
        second_pid = second.scalar(text("SELECT pg_backend_pid()"))

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                SqlAlchemyAnalysisJobStore(second).claim, job.id, now=NOW
            )
            try:
                assert _wait_until_blocked_on_lock(database_engine, second_pid)
            finally:
                first.commit()
            assert future.result(timeout=15) is False
        second.commit()

        with session_factory() as check:
            claimed = SqlAlchemyAnalysisJobStore(check).get_by_id(job.id)
            assert claimed is not None
            assert claimed.status is AnalysisJobStatus.RUNNING
            assert claimed.attempt == 1
    finally:
        first.rollback()
        second.rollback()
        first.close()
        second.close()
        with session_factory() as cleanup:
            cleanup.execute(
                delete(RepositoryModel).where(RepositoryModel.id == repository_id)
            )
            cleanup.commit()


def _wait_until_blocked_on_lock(engine: Engine, pid: int) -> bool:
    deadline = time.monotonic() + 5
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
