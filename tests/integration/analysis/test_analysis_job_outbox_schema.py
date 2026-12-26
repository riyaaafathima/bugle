import subprocess
import sys
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus
from bugle.modules.analysis.infrastructure import (
    OUTBOX_UNPUBLISHED_INDEX,
    AnalysisJobModel,
    AnalysisJobOutboxModel,
    SqlAlchemyAnalysisJobStore,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
HEAD_REVISION = "a9d3e7b1c4f2"
PREVIOUS_REVISION = "c4e8a1b7d2f0"


@pytest.fixture(scope="session", autouse=True)
def require_outbox_table(database_engine: Engine) -> None:
    if not inspect(database_engine).has_table("analysis_job_outbox"):
        pytest.skip("analysis_job_outbox table missing; run `alembic upgrade head`")


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


def _save_job(session: Session, *, status: str = "queued") -> AnalysisJob:
    job = AnalysisJob(repository_id=_create_repository(session), created_at=CREATED_AT)
    if status == "running":
        job = job.start(now=CREATED_AT)
    elif status == "succeeded":
        job = job.start(now=CREATED_AT).succeed(now=CREATED_AT)
    elif status == "failed":
        job = job.start(now=CREATED_AT).fail(
            error_code="clone_failed",
            error_message="Failed.",
            now=CREATED_AT,
        )
    SqlAlchemyAnalysisJobStore(session).save(job)
    session.flush()
    return job


def _outbox_row(
    job_id: UUID,
    *,
    attempts: int = 0,
) -> AnalysisJobOutboxModel:
    return AnalysisJobOutboxModel(
        id=uuid4(),
        analysis_job_id=job_id,
        created_at=CREATED_AT,
        published_at=None,
        attempts=attempts,
        next_attempt_at=None,
        last_error=None,
    )


def test_orm_model_persists_a_pending_outbox_row(db_session: Session) -> None:
    job = _save_job(db_session)
    row = _outbox_row(job.id)

    db_session.add(row)
    db_session.flush()
    db_session.expunge_all()

    stored = db_session.get(AnalysisJobOutboxModel, row.id)
    assert stored is not None
    assert stored.analysis_job_id == job.id
    assert stored.created_at == CREATED_AT
    assert stored.published_at is None
    assert stored.attempts == 0
    assert stored.next_attempt_at is None
    assert stored.last_error is None


def test_analysis_job_id_is_unique(db_session: Session) -> None:
    job = _save_job(db_session)
    db_session.add(_outbox_row(job.id))
    db_session.flush()

    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(_outbox_row(job.id))
        db_session.flush()


def test_attempts_cannot_be_negative(db_session: Session) -> None:
    job = _save_job(db_session)

    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(_outbox_row(job.id, attempts=-1))
        db_session.flush()


def test_outbox_row_requires_an_existing_analysis_job(db_session: Session) -> None:
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(_outbox_row(uuid4()))
        db_session.flush()


def test_deleting_an_analysis_job_cascades_to_its_outbox_row(
    db_session: Session,
) -> None:
    job = _save_job(db_session)
    row = _outbox_row(job.id)
    db_session.add(row)
    db_session.flush()

    db_session.execute(delete(AnalysisJobModel).where(AnalysisJobModel.id == job.id))
    db_session.flush()
    db_session.expunge_all()

    assert db_session.get(AnalysisJobOutboxModel, row.id) is None


def test_partial_unpublished_index_exists(database_engine: Engine) -> None:
    indexes = {
        index["name"]: index
        for index in inspect(database_engine).get_indexes("analysis_job_outbox")
    }

    unpublished = indexes[OUTBOX_UNPUBLISHED_INDEX]
    assert unpublished["unique"] is False
    assert unpublished["column_names"] == ["next_attempt_at", "created_at", "id"]
    dialect_options = unpublished.get("dialect_options") or {}
    where = dialect_options.get("postgresql_where")
    assert where is not None
    assert "published_at IS NULL" in str(where)


def _alembic(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args], check=True)


def test_migration_backfills_queued_jobs_and_downgrade_drops_only_the_outbox() -> None:
    session_factory = get_session_factory()
    repository_ids: list[UUID] = []
    queued_id: UUID | None = None
    running_id: UUID | None = None

    try:
        _alembic("downgrade", PREVIOUS_REVISION)
        with session_factory() as session:
            inspector = inspect(session.get_bind())
            assert inspector.has_table("analysis_job_outbox") is False
            queued = _save_job(session, status="queued")
            running = _save_job(session, status="running")
            repository_ids.extend([queued.repository_id, running.repository_id])
            queued_id = queued.id
            running_id = running.id
            session.commit()

        _alembic("upgrade", HEAD_REVISION)

        with session_factory() as session:
            inspector = inspect(session.get_bind())
            assert inspector.has_table("analysis_job_outbox") is True
            rows = list(session.scalars(select(AnalysisJobOutboxModel)))
            by_job = {row.analysis_job_id: row for row in rows}
            assert queued_id in by_job
            pending = by_job[queued_id]
            assert pending.published_at is None
            assert pending.attempts == 0
            assert pending.created_at == CREATED_AT
            assert running_id not in by_job
            queued_job = session.get(AnalysisJobModel, queued_id)
            running_job = session.get(AnalysisJobModel, running_id)
            assert queued_job is not None
            assert queued_job.status == AnalysisJobStatus.QUEUED
            assert running_job is not None
            assert running_job.status == AnalysisJobStatus.RUNNING

        _alembic("downgrade", PREVIOUS_REVISION)
        with session_factory() as session:
            inspector = inspect(session.get_bind())
            assert inspector.has_table("analysis_job_outbox") is False
            assert inspector.has_table("analysis_jobs") is True
            assert inspector.has_table("code_graphs") is True
            assert session.get(AnalysisJobModel, queued_id) is not None
            assert session.get(AnalysisJobModel, running_id) is not None
    finally:
        _alembic("upgrade", "head")
        if repository_ids:
            with session_factory() as session:
                session.execute(
                    delete(RepositoryModel).where(
                        RepositoryModel.id.in_(repository_ids)
                    )
                )
                session.commit()
