from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure import (
    AnalysisJobOutboxModel,
    SqlAlchemyAnalysisJobOutboxStore,
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyAnalysisUnitOfWorkFactory,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="session", autouse=True)
def require_outbox_table(database_engine: Engine) -> None:
    if not inspect(database_engine).has_table("analysis_job_outbox"):
        pytest.skip("analysis_job_outbox table missing; run `alembic upgrade head`")


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyAnalysisJobOutboxStore:
    return SqlAlchemyAnalysisJobOutboxStore(db_session)


@pytest.fixture
def worker_engine(database_engine: Engine) -> Iterator[Engine]:
    engine = create_engine(database_engine.url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture
def worker_sessions(worker_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=worker_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def committed_repositories(
    worker_sessions: sessionmaker[Session],
) -> Iterator[list[UUID]]:
    created: list[UUID] = []
    yield created
    with session_scope(worker_sessions) as session:
        session.execute(delete(RepositoryModel).where(RepositoryModel.id.in_(created)))


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


def _save_queued_job(session: Session) -> AnalysisJob:
    job = AnalysisJob(repository_id=_create_repository(session), created_at=CREATED_AT)
    SqlAlchemyAnalysisJobStore(session).save(job)
    session.flush()
    return job


def _outbox_for_job(session: Session, job_id: UUID) -> AnalysisJobOutboxModel | None:
    return session.scalars(
        select(AnalysisJobOutboxModel).where(
            AnalysisJobOutboxModel.analysis_job_id == job_id
        )
    ).one_or_none()


def test_add_pending_creates_a_record_for_the_analysis_job(
    store: SqlAlchemyAnalysisJobOutboxStore, db_session: Session
) -> None:
    job = _save_queued_job(db_session)

    store.add_pending(job.id, created_at=CREATED_AT)
    db_session.expunge_all()

    stored = _outbox_for_job(db_session, job.id)
    assert stored is not None
    assert stored.analysis_job_id == job.id
    assert stored.created_at == CREATED_AT


def test_add_pending_applies_unpublished_defaults(
    store: SqlAlchemyAnalysisJobOutboxStore, db_session: Session
) -> None:
    job = _save_queued_job(db_session)

    store.add_pending(job.id, created_at=CREATED_AT)
    db_session.expunge_all()

    stored = _outbox_for_job(db_session, job.id)
    assert stored is not None
    assert stored.published_at is None
    assert stored.attempts == 0
    assert stored.next_attempt_at is None
    assert stored.last_error is None


def test_store_uses_the_injected_session(db_session: Session) -> None:
    job = _save_queued_job(db_session)
    store = SqlAlchemyAnalysisJobOutboxStore(db_session)

    store.add_pending(job.id, created_at=CREATED_AT)

    stored = db_session.scalars(
        select(AnalysisJobOutboxModel).where(
            AnalysisJobOutboxModel.analysis_job_id == job.id
        )
    ).one()
    assert stored.analysis_job_id == job.id


def test_store_does_not_commit(
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
) -> None:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    job = AnalysisJob(repository_id=repository.id, created_at=CREATED_AT)
    with session_scope(worker_sessions) as session:
        SqlAlchemyRepositoryStore(session).save(repository)
        SqlAlchemyAnalysisJobStore(session).save(job)
    committed_repositories.append(repository.id)

    session = worker_sessions()
    try:
        SqlAlchemyAnalysisJobOutboxStore(session).add_pending(
            job.id, created_at=CREATED_AT
        )
        with worker_sessions() as observer:
            assert _outbox_for_job(observer, job.id) is None
        session.commit()
    finally:
        session.close()

    with worker_sessions() as observer:
        assert _outbox_for_job(observer, job.id) is not None


def test_duplicate_pending_record_surfaces_integrity_error(
    store: SqlAlchemyAnalysisJobOutboxStore, db_session: Session
) -> None:
    job = _save_queued_job(db_session)
    store.add_pending(job.id, created_at=CREATED_AT)

    with pytest.raises(IntegrityError):
        store.add_pending(job.id, created_at=CREATED_AT)


def test_unit_of_work_exposes_outbox_on_the_shared_session(
    worker_sessions: sessionmaker[Session],
) -> None:
    factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

    with factory() as uow:
        assert isinstance(uow.outbox, SqlAlchemyAnalysisJobOutboxStore)
        assert uow.outbox._session is uow.jobs._session


def test_job_and_outbox_commit_together(
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
) -> None:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    job = AnalysisJob(repository_id=repository.id, created_at=CREATED_AT)
    factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

    with factory() as uow:
        uow.repositories.save(repository)
        uow.jobs.save(job)
        uow.outbox.add_pending(job.id, created_at=CREATED_AT)
    committed_repositories.append(repository.id)

    with worker_sessions() as session:
        loaded_job = SqlAlchemyAnalysisJobStore(session).get_by_id(job.id)
        loaded_outbox = _outbox_for_job(session, job.id)

    assert loaded_job is not None
    assert loaded_job.id == job.id
    assert loaded_outbox is not None
    assert loaded_outbox.analysis_job_id == job.id
    assert loaded_outbox.published_at is None


def test_rollback_leaves_neither_job_nor_outbox_record(
    worker_sessions: sessionmaker[Session],
    committed_repositories: list[UUID],
) -> None:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    job = AnalysisJob(repository_id=repository.id, created_at=CREATED_AT)
    factory = SqlAlchemyAnalysisUnitOfWorkFactory(worker_sessions)

    with session_scope(worker_sessions) as session:
        SqlAlchemyRepositoryStore(session).save(repository)
    committed_repositories.append(repository.id)

    with pytest.raises(RuntimeError, match="boom"), factory() as uow:
        uow.jobs.save(job)
        uow.outbox.add_pending(job.id, created_at=CREATED_AT)
        raise RuntimeError("boom")

    with worker_sessions() as session:
        assert SqlAlchemyAnalysisJobStore(session).get_by_id(job.id) is None
        assert _outbox_for_job(session, job.id) is None
