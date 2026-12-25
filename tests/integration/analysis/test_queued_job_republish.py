from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.application.republish_queued_jobs import (
    RepublishQueuedJobs,
)
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus
from bugle.modules.analysis.infrastructure import (
    AnalysisJobModel,
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyQueuedJobReservation,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
NOW = CREATED_AT + timedelta(minutes=10)
GRACE = timedelta(seconds=60)
COOLDOWN = timedelta(seconds=300)
BATCH = 10_000


class RecordingDispatcher:
    def __init__(self) -> None:
        self.calls: list[UUID] = []
        self.errors: dict[UUID, Exception] = {}

    def dispatch(self, job_id: UUID) -> None:
        self.calls.append(job_id)
        error = self.errors.get(job_id)
        if error is not None:
            raise error


class SessionReservation:
    """Reserve on the test session so unrelated rows roll back with the test."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def reserve(
        self,
        *,
        now: datetime,
        grace_period: timedelta,
        cooldown: timedelta,
        limit: int,
    ) -> tuple[UUID, ...]:
        reserved = SqlAlchemyAnalysisJobStore(
            self._session
        ).reserve_queued_for_republish(
            now=now,
            grace_period=grace_period,
            cooldown=cooldown,
            limit=limit,
        )
        self._session.flush()
        return tuple(reserved)


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyAnalysisJobStore:
    return SqlAlchemyAnalysisJobStore(db_session)


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


def _save_job(
    store: SqlAlchemyAnalysisJobStore,
    session: Session,
    *,
    created_at: datetime = CREATED_AT,
    last_dispatched_at: datetime | None = None,
    status: str = "queued",
) -> AnalysisJob:
    job = AnalysisJob(
        repository_id=_create_repository(session),
        created_at=created_at,
        last_dispatched_at=last_dispatched_at,
    )
    if status == "running":
        job = job.start(now=created_at + timedelta(seconds=1))
    elif status == "succeeded":
        job = job.start(now=created_at + timedelta(seconds=1)).succeed(
            now=created_at + timedelta(seconds=2)
        )
    elif status == "failed":
        job = job.start(now=created_at + timedelta(seconds=1)).fail(
            error_code="clone_failed",
            error_message="Failed.",
            now=created_at + timedelta(seconds=2),
        )
    store.save(job)
    session.flush()
    return job


def _skip_if_other_queued_jobs(session: Session, allowed: set[UUID]) -> None:
    queued_ids = set(
        session.scalars(
            select(AnalysisJobModel.id).where(
                AnalysisJobModel.status == AnalysisJobStatus.QUEUED
            )
        )
    )
    if queued_ids - allowed:
        pytest.skip("shared database has other queued analysis jobs")


def _reserve(
    store: SqlAlchemyAnalysisJobStore,
    *,
    now: datetime = NOW,
    grace_period: timedelta = GRACE,
    cooldown: timedelta = COOLDOWN,
    limit: int = BATCH,
) -> tuple[UUID, ...]:
    return tuple(
        store.reserve_queued_for_republish(
            now=now,
            grace_period=grace_period,
            cooldown=cooldown,
            limit=limit,
        )
    )


def test_queued_job_without_dispatch_timestamp_is_reserved(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session)

    reserved = _reserve(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id in reserved
    assert stored is not None
    assert stored.status is AnalysisJobStatus.QUEUED
    assert stored.last_dispatched_at == NOW
    assert stored.attempt == 0
    assert stored.started_at is None


def test_queued_job_inside_grace_period_is_not_reserved(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session, created_at=NOW - timedelta(seconds=30))

    reserved = _reserve(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in reserved
    assert stored is not None
    assert stored.last_dispatched_at is None
    assert stored.status is AnalysisJobStatus.QUEUED


def test_queued_job_inside_cooldown_is_not_reserved(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(
        store,
        db_session,
        last_dispatched_at=NOW - timedelta(seconds=30),
    )

    reserved = _reserve(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in reserved
    assert stored is not None
    assert stored.last_dispatched_at == NOW - timedelta(seconds=30)


def test_queued_job_is_eligible_after_cooldown(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(
        store,
        db_session,
        last_dispatched_at=NOW - COOLDOWN,
    )

    reserved = _reserve(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id in reserved
    assert stored is not None
    assert stored.status is AnalysisJobStatus.QUEUED
    assert stored.last_dispatched_at == NOW


@pytest.mark.parametrize("status", ["running", "succeeded", "failed"])
def test_non_queued_jobs_are_not_reserved(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, status: str
) -> None:
    job = _save_job(store, db_session, status=status)

    reserved = _reserve(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in reserved
    assert stored is not None
    assert stored.status.value == status
    assert stored.last_dispatched_at is None


def test_reservation_uses_deterministic_order_and_bounded_batch(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    _skip_if_other_queued_jobs(db_session, set())
    older = _save_job(store, db_session, created_at=CREATED_AT)
    newer = _save_job(store, db_session, created_at=CREATED_AT + timedelta(seconds=1))
    newest = _save_job(store, db_session, created_at=CREATED_AT + timedelta(seconds=2))

    reserved = _reserve(store, limit=2)

    db_session.expunge_all()
    stored_newest = store.get_by_id(newest.id)
    stored_older = store.get_by_id(older.id)
    assert reserved == (older.id, newer.id)
    assert stored_newest is not None
    assert stored_newest.last_dispatched_at is None
    assert stored_older is not None
    assert stored_older.status is AnalysisJobStatus.QUEUED


def test_record_dispatch_attempt_does_not_change_status(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session)

    store.record_dispatch_attempt(job.id, now=NOW)
    db_session.expunge_all()

    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.QUEUED
    assert stored.last_dispatched_at == NOW
    assert stored.attempt == 0


def test_later_save_preserves_last_dispatched_at(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session)
    store.record_dispatch_attempt(job.id, now=NOW)
    db_session.expunge_all()
    dispatched = store.get_by_id(job.id)
    assert dispatched is not None

    store.save(dispatched.start(now=NOW + timedelta(seconds=1)))
    db_session.expunge_all()

    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.RUNNING
    assert stored.last_dispatched_at == NOW


def test_republisher_publication_failure_leaves_job_queued(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session)
    dispatcher = RecordingDispatcher()
    dispatcher.errors[job.id] = ConnectionError("redis unavailable")
    republisher = RepublishQueuedJobs(
        SessionReservation(db_session),
        dispatcher,
        batch_size=BATCH,
        grace_period=GRACE,
        cooldown=COOLDOWN,
        clock=lambda: NOW,
    )

    result = republisher.run()

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id in result.reserved
    assert job.id in result.failed
    assert stored is not None
    assert stored.status is AnalysisJobStatus.QUEUED
    assert stored.error_code is None
    assert stored.last_dispatched_at == NOW
    assert stored.attempt == 0


def test_duplicate_delivery_is_safe_through_atomic_claim(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_job(store, db_session)
    dispatcher = RecordingDispatcher()
    republisher = RepublishQueuedJobs(
        SessionReservation(db_session),
        dispatcher,
        batch_size=BATCH,
        grace_period=GRACE,
        cooldown=COOLDOWN,
        clock=lambda: NOW,
    )

    first = republisher.run()
    second = republisher.run()

    assert job.id in first.published
    assert job.id not in second.reserved
    dispatcher.dispatch(job.id)
    assert dispatcher.calls.count(job.id) == 2

    assert store.claim(job.id, now=NOW + timedelta(seconds=1)) is True
    assert store.claim(job.id, now=NOW + timedelta(seconds=2)) is False
    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.RUNNING
    assert stored.attempt == 1


def test_concurrent_republishers_reserve_a_job_once() -> None:
    session_factory = get_session_factory()
    with session_factory() as setup:
        _skip_if_other_queued_jobs(setup, set())
        repository_id = _create_repository(setup)
        job = AnalysisJob(repository_id=repository_id, created_at=CREATED_AT)
        SqlAlchemyAnalysisJobStore(setup).save(job)
        setup.commit()

    def reserve() -> tuple[UUID, ...]:
        return tuple(
            SqlAlchemyQueuedJobReservation(session_factory).reserve(
                now=NOW,
                grace_period=GRACE,
                cooldown=COOLDOWN,
                limit=BATCH,
            )
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(reserve)
            second = executor.submit(reserve)
            reserved = [first.result(timeout=15), second.result(timeout=15)]

        owners = [batch for batch in reserved if job.id in batch]
        assert len(owners) == 1
        with session_factory() as check:
            stored = SqlAlchemyAnalysisJobStore(check).get_by_id(job.id)
            assert stored is not None
            assert stored.status is AnalysisJobStatus.QUEUED
            assert stored.last_dispatched_at == NOW
            assert stored.attempt == 0
    finally:
        with session_factory() as cleanup:
            cleanup.execute(
                delete(RepositoryModel).where(RepositoryModel.id == repository_id)
            )
            cleanup.commit()
