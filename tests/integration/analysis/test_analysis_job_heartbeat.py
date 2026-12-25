from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import SqlAlchemyAnalysisJobStore
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
STARTED_AT = CREATED_AT + timedelta(minutes=2)
LATER = STARTED_AT + timedelta(minutes=3)
EARLIER = STARTED_AT + timedelta(minutes=1)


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
def running_job(db_session: Session, store: SqlAlchemyAnalysisJobStore) -> AnalysisJob:
    job = AnalysisJob(
        repository_id=_create_repository(db_session), created_at=CREATED_AT
    )
    store.save(job)
    assert store.claim(job.id, now=STARTED_AT) is True
    claimed = store.get_by_id(job.id)
    assert claimed is not None
    return claimed


def test_claim_initializes_the_first_heartbeat(
    store: SqlAlchemyAnalysisJobStore, running_job: AnalysisJob
) -> None:
    assert running_job.status is AnalysisJobStatus.RUNNING
    assert running_job.heartbeat_at == STARTED_AT
    assert running_job.started_at == STARTED_AT


def test_heartbeat_refreshes_running_job_without_changing_lifecycle(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    assert store.heartbeat(running_job.id, now=LATER) is True

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.heartbeat_at == LATER
    assert stored.status is AnalysisJobStatus.RUNNING
    assert stored.stage is AnalysisStage.CLONING
    assert stored.attempt == 1
    assert stored.started_at == STARTED_AT
    assert stored.finished_at is None


def test_heartbeat_does_not_move_backwards(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    assert store.heartbeat(running_job.id, now=LATER) is True

    assert store.heartbeat(running_job.id, now=EARLIER) is True

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.heartbeat_at == LATER
    assert stored.status is AnalysisJobStatus.RUNNING


def test_heartbeat_handles_null_heartbeat(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    store.save(
        AnalysisJob(
            repository_id=running_job.repository_id,
            id=running_job.id,
            status=running_job.status,
            stage=running_job.stage,
            attempt=running_job.attempt,
            created_at=running_job.created_at,
            started_at=running_job.started_at,
            heartbeat_at=None,
        )
    )

    assert store.heartbeat(running_job.id, now=LATER) is True

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.heartbeat_at == LATER


@pytest.mark.parametrize("status", ["queued", "succeeded", "failed"])
def test_heartbeat_does_not_update_non_running_jobs(
    store: SqlAlchemyAnalysisJobStore,
    db_session: Session,
    status: str,
) -> None:
    job = AnalysisJob(
        repository_id=_create_repository(db_session), created_at=CREATED_AT
    )
    if status == "succeeded":
        job = job.start(now=STARTED_AT).succeed(now=LATER)
    elif status == "failed":
        job = job.start(now=STARTED_AT).fail(
            error_code="clone_failed", error_message="Failed.", now=LATER
        )
    store.save(job)
    before = store.get_by_id(job.id)

    assert store.heartbeat(job.id, now=LATER + timedelta(minutes=1)) is False

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert stored == before
    assert stored is not None
    assert stored.status.value == status


def test_missing_job_heartbeat_returns_false(store: SqlAlchemyAnalysisJobStore) -> None:
    assert store.heartbeat(uuid4(), now=LATER) is False


def test_duplicate_claim_is_still_refused_after_heartbeat(
    store: SqlAlchemyAnalysisJobStore, running_job: AnalysisJob
) -> None:
    assert store.heartbeat(running_job.id, now=LATER) is True

    assert store.claim(running_job.id, now=LATER + timedelta(minutes=1)) is False
