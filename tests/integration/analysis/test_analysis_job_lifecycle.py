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
COMMIT_SHA = "0123456789abcdef0123456789abcdef01234567"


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


def _fail_as_recovery(store: SqlAlchemyAnalysisJobStore, job_id: UUID) -> None:
    assert store.fail(
        job_id,
        error_code="worker_lost",
        error_message="The analysis worker stopped responding.",
        now=LATER,
    )


def test_enter_stage_updates_only_stage_and_heartbeat(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    assert store.enter_stage(running_job.id, AnalysisStage.PARSING, now=LATER) is True

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.stage is AnalysisStage.PARSING
    assert stored.heartbeat_at == LATER
    assert stored.status is AnalysisJobStatus.RUNNING
    assert stored.attempt == 1
    assert stored.started_at == STARTED_AT


def test_stage_transition_cannot_resurrect_a_failed_job(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    loaded = store.get_by_id(running_job.id)
    assert loaded is not None
    _fail_as_recovery(store, running_job.id)

    assert store.enter_stage(running_job.id, AnalysisStage.PARSING, now=LATER) is False

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.stage is AnalysisStage.CLONING
    assert stored.error_code == "worker_lost"


def test_success_cannot_overwrite_a_failed_job(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    _fail_as_recovery(store, running_job.id)

    assert store.succeed(running_job.id, commit_sha=COMMIT_SHA, now=LATER) is False

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.commit_sha is None
    assert stored.error_code == "worker_lost"


def test_success_commits_before_a_later_conditional_failure(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    assert store.succeed(running_job.id, commit_sha=COMMIT_SHA, now=LATER) is True

    assert (
        store.fail(
            running_job.id,
            error_code="worker_lost",
            error_message="The analysis worker stopped responding.",
            now=LATER + timedelta(minutes=1),
        )
        is False
    )

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.SUCCEEDED
    assert stored.commit_sha == COMMIT_SHA
    assert stored.error_code is None


@pytest.mark.parametrize("terminal", ["succeeded", "failed"])
def test_failure_cannot_overwrite_a_terminal_job(
    store: SqlAlchemyAnalysisJobStore,
    db_session: Session,
    running_job: AnalysisJob,
    terminal: str,
) -> None:
    if terminal == "succeeded":
        assert store.succeed(running_job.id, commit_sha=COMMIT_SHA, now=LATER) is True
    else:
        _fail_as_recovery(store, running_job.id)
    before = store.get_by_id(running_job.id)

    assert (
        store.fail(
            running_job.id,
            error_code="internal_error",
            error_message="An internal error occurred while analysing the repository.",
            now=LATER + timedelta(minutes=1),
        )
        is False
    )

    db_session.expunge_all()
    assert store.get_by_id(running_job.id) == before


def test_queued_job_remains_eligible_for_failure(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = AnalysisJob(
        repository_id=_create_repository(db_session), created_at=CREATED_AT
    )
    store.save(job)

    assert (
        store.fail(
            job.id,
            error_code="dispatch_failed",
            error_message="Could not queue analysis.",
            now=LATER,
        )
        is True
    )

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.stage is None
    assert stored.attempt == 0


def test_heartbeat_still_requires_a_running_job(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, running_job: AnalysisJob
) -> None:
    _fail_as_recovery(store, running_job.id)

    assert store.heartbeat(running_job.id, now=LATER + timedelta(minutes=1)) is False

    db_session.expunge_all()
    stored = store.get_by_id(running_job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.heartbeat_at == STARTED_AT
