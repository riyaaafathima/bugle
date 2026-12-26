from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.application import StartAnalysis
from bugle.modules.analysis.application.failures import WORKER_LOST
from bugle.modules.analysis.application.recover_stale_running_jobs import (
    RecoverStaleRunningJobs,
)
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import (
    AnalysisJobModel,
    SqlAlchemyAnalysisJobStore,
    SqlAlchemyStaleRunningJobRecovery,
)
from bugle.modules.code_intelligence.domain import CodeGraph
from bugle.modules.code_intelligence.infrastructure import (
    CodeGraphModel,
    SqlAlchemyGraphStore,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
    TemporaryWorkspaceFactory,
)

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
THRESHOLD = timedelta(seconds=60)
BATCH = 10_000
COMMIT_SHA = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture(scope="session", autouse=True)
def require_code_graphs_table(database_engine) -> None:
    if not inspect(database_engine).has_table("code_graphs"):
        pytest.skip("code_graphs table missing; run `alembic upgrade head`")


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyAnalysisJobStore:
    return SqlAlchemyAnalysisJobStore(db_session)


def _now() -> datetime:
    return datetime.now(UTC)


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


def _save_running_job(
    store: SqlAlchemyAnalysisJobStore,
    session: Session,
    *,
    heartbeat_at: datetime | None,
    started_at: datetime | None = None,
    commit_sha: str | None = None,
    stage: AnalysisStage = AnalysisStage.PARSING,
) -> AnalysisJob:
    started = started_at or CREATED_AT + timedelta(seconds=1)
    job = AnalysisJob(
        repository_id=_create_repository(session),
        created_at=CREATED_AT,
        status=AnalysisJobStatus.RUNNING,
        stage=stage,
        attempt=1,
        commit_sha=commit_sha,
        started_at=started,
        heartbeat_at=heartbeat_at,
    )
    store.save(job)
    session.flush()
    return job


def _save_job(
    store: SqlAlchemyAnalysisJobStore,
    session: Session,
    *,
    status: str,
) -> AnalysisJob:
    job = AnalysisJob(
        repository_id=_create_repository(session),
        created_at=CREATED_AT,
    )
    started = CREATED_AT + timedelta(seconds=1)
    finished = CREATED_AT + timedelta(seconds=2)
    if status == "running":
        job = job.start(now=started)
    elif status == "succeeded":
        job = job.start(now=started).succeed(now=finished)
    elif status == "failed":
        job = job.start(now=started).fail(
            error_code="clone_failed",
            error_message="Failed.",
            now=finished,
        )
    store.save(job)
    session.flush()
    return job


def _recover(
    store: SqlAlchemyAnalysisJobStore,
    *,
    stale_threshold: timedelta = THRESHOLD,
    limit: int = BATCH,
) -> tuple[UUID, ...]:
    return tuple(
        store.recover_stale_running(stale_threshold=stale_threshold, limit=limit)
    )


def _skip_if_other_running_jobs(session: Session, allowed: set[UUID]) -> None:
    running_ids = set(
        session.scalars(
            select(AnalysisJobModel.id).where(
                AnalysisJobModel.status == AnalysisJobStatus.RUNNING
            )
        )
    )
    if running_ids - allowed:
        pytest.skip("shared database has other running analysis jobs")


def _graph_header(session: Session, job_id: UUID) -> CodeGraphModel | None:
    return session.scalars(
        select(CodeGraphModel).where(CodeGraphModel.analysis_job_id == job_id)
    ).one_or_none()


def test_fresh_heartbeat_is_not_recovered(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store,
        db_session,
        heartbeat_at=_now(),
        started_at=CREATED_AT + timedelta(seconds=1),
    )

    recovered = _recover(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.RUNNING
    assert stored.error_code is None
    assert stored.finished_at is None


def test_stale_running_job_is_recovered(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    heartbeat_at = _now() - timedelta(minutes=5)
    started_at = CREATED_AT + timedelta(seconds=1)
    job = _save_running_job(
        store,
        db_session,
        heartbeat_at=heartbeat_at,
        started_at=started_at,
        commit_sha=COMMIT_SHA,
    )

    recovered = _recover(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    repository = SqlAlchemyRepositoryStore(db_session).get_by_id(job.repository_id)
    assert job.id in recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.error_code == WORKER_LOST.code
    assert stored.error_message == WORKER_LOST.message
    assert stored.finished_at is not None
    assert stored.attempt == 1
    assert stored.started_at == started_at
    assert stored.commit_sha == COMMIT_SHA
    assert stored.stage is AnalysisStage.PARSING
    assert stored.heartbeat_at == heartbeat_at
    assert repository is not None
    assert repository.status is RepositoryStatus.PENDING
    assert _graph_header(db_session, job.id) is None


@pytest.mark.parametrize("status", ["queued", "succeeded", "failed"])
def test_non_running_jobs_are_not_recovered(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, status: str
) -> None:
    job = _save_job(store, db_session, status=status)
    before = store.get_by_id(job.id)

    recovered = _recover(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in recovered
    assert stored == before
    assert stored is not None
    assert stored.status.value == status


def test_null_heartbeat_running_job_is_recovered(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    started_at = _now()
    job = _save_running_job(
        store,
        db_session,
        heartbeat_at=None,
        started_at=started_at,
    )

    recovered = _recover(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id in recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.error_code == WORKER_LOST.code
    assert stored.started_at == started_at
    assert stored.heartbeat_at is None
    assert stored.attempt == 1


def test_recovery_does_not_use_started_at_as_a_heartbeat(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store,
        db_session,
        heartbeat_at=_now(),
        started_at=CREATED_AT + timedelta(seconds=1),
    )

    recovered = _recover(store)

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.RUNNING


def test_recovery_uses_deterministic_order_and_bounded_batch(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    _skip_if_other_running_jobs(db_session, set())
    older = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=10)
    )
    newer = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=8)
    )
    newest = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=6)
    )

    recovered = _recover(store, limit=2)

    db_session.expunge_all()
    stored_newest = store.get_by_id(newest.id)
    assert recovered == (older.id, newer.id)
    assert stored_newest is not None
    assert stored_newest.status is AnalysisJobStatus.RUNNING


def test_late_heartbeat_cannot_update_a_recovered_job(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=5)
    )
    assert job.id in _recover(store)

    assert store.heartbeat(job.id, now=_now()) is False

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.error_code == WORKER_LOST.code


def test_late_stage_transition_cannot_resurrect_a_recovered_job(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=5)
    )
    assert job.id in _recover(store)

    assert store.enter_stage(job.id, AnalysisStage.BUILDING_GRAPH, now=_now()) is False

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.stage is AnalysisStage.PARSING
    assert stored.error_code == WORKER_LOST.code


def test_late_success_cannot_persist_a_graph_or_mark_repository_ready(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=5)
    )
    assert job.id in _recover(store)

    succeeded = store.succeed(job.id, commit_sha=COMMIT_SHA, now=_now())
    if succeeded:
        SqlAlchemyGraphStore(db_session).save(job.id, CodeGraph(()), ())
        repository = SqlAlchemyRepositoryStore(db_session).get_by_id(job.repository_id)
        assert repository is not None
        SqlAlchemyRepositoryStore(db_session).save(
            Repository(
                id=repository.id,
                name=repository.name,
                remote_url=repository.remote_url,
                default_branch=repository.default_branch,
                status=RepositoryStatus.READY,
                created_at=repository.created_at,
            )
        )

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    repository = SqlAlchemyRepositoryStore(db_session).get_by_id(job.repository_id)
    assert succeeded is False
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.commit_sha is None
    assert stored.error_code == WORKER_LOST.code
    assert repository is not None
    assert repository.status is RepositoryStatus.PENDING
    assert _graph_header(db_session, job.id) is None


def test_new_analysis_can_be_created_after_recovery(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=5)
    )
    assert job.id in _recover(store)

    result = StartAnalysis(SqlAlchemyRepositoryStore(db_session), store).start(
        job.repository_id
    )

    db_session.expunge_all()
    recovered = store.get_by_id(job.id)
    latest = store.get_latest_by_repository_id(job.repository_id)
    assert result.created is True
    assert result.job.id != job.id
    assert result.job.status is AnalysisJobStatus.QUEUED
    assert recovered is not None
    assert recovered.status is AnalysisJobStatus.FAILED
    assert latest is not None
    assert latest.id == result.job.id


class SessionRecovery:
    """Recover on the test session so unrelated rows roll back with the test."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def recover(
        self,
        *,
        stale_threshold: timedelta,
        limit: int,
    ) -> tuple[UUID, ...]:
        recovered = SqlAlchemyAnalysisJobStore(self._session).recover_stale_running(
            stale_threshold=stale_threshold,
            limit=limit,
        )
        self._session.flush()
        return tuple(recovered)


def test_recovery_does_not_delete_a_workspace_an_old_worker_may_still_use(
    store: SqlAlchemyAnalysisJobStore, db_session: Session, tmp_path: Path
) -> None:
    job = _save_running_job(
        store, db_session, heartbeat_at=_now() - timedelta(minutes=5)
    )
    factory = TemporaryWorkspaceFactory(root=tmp_path / "workspaces")
    workspace = factory.create(job.id)
    leftover = workspace.path / "clone.txt"
    leftover.write_text("still in use\n", encoding="utf-8")
    recovery = RecoverStaleRunningJobs(
        SessionRecovery(db_session),
        batch_size=BATCH,
        stale_threshold=THRESHOLD,
    )

    result = recovery.run()

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    started = StartAnalysis(SqlAlchemyRepositoryStore(db_session), store).start(
        job.repository_id
    )
    new_workspace = factory.create(started.job.id)
    (new_workspace.path / "fresh.txt").write_text("new job\n", encoding="utf-8")
    assert job.id in result.recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.FAILED
    assert stored.error_code == WORKER_LOST.code
    assert workspace.path.is_dir()
    assert leftover.read_text(encoding="utf-8") == "still in use\n"
    assert started.job.id != job.id
    assert new_workspace.path != workspace.path
    assert (new_workspace.path / "fresh.txt").read_text(encoding="utf-8") == "new job\n"
    workspace.cleanup()
    assert not workspace.path.exists()
    assert (new_workspace.path / "fresh.txt").is_file()
    new_workspace.cleanup()


def test_concurrent_recovery_processes_recover_a_job_once() -> None:
    session_factory = get_session_factory()
    with session_factory() as setup:
        _skip_if_other_running_jobs(setup, set())
        repository_id = _create_repository(setup)
        started_at = CREATED_AT + timedelta(seconds=1)
        job = AnalysisJob(
            repository_id=repository_id,
            created_at=CREATED_AT,
            status=AnalysisJobStatus.RUNNING,
            stage=AnalysisStage.CLONING,
            attempt=1,
            started_at=started_at,
            heartbeat_at=_now() - timedelta(minutes=5),
        )
        SqlAlchemyAnalysisJobStore(setup).save(job)
        setup.commit()

    def recover() -> tuple[UUID, ...]:
        return tuple(
            SqlAlchemyStaleRunningJobRecovery(session_factory).recover(
                stale_threshold=THRESHOLD,
                limit=BATCH,
            )
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(recover)
            second = executor.submit(recover)
            recovered = [first.result(timeout=15), second.result(timeout=15)]

        owners = [batch for batch in recovered if job.id in batch]
        assert len(owners) == 1
        with session_factory() as check:
            stored = SqlAlchemyAnalysisJobStore(check).get_by_id(job.id)
            repository = SqlAlchemyRepositoryStore(check).get_by_id(repository_id)
            assert stored is not None
            assert stored.status is AnalysisJobStatus.FAILED
            assert stored.error_code == WORKER_LOST.code
            assert stored.attempt == 1
            assert stored.started_at == started_at
            assert repository is not None
            assert repository.status is RepositoryStatus.PENDING
            assert (
                check.scalars(
                    select(CodeGraphModel).where(
                        CodeGraphModel.analysis_job_id == job.id
                    )
                ).one_or_none()
                is None
            )
    finally:
        with session_factory() as cleanup:
            cleanup.execute(
                delete(RepositoryModel).where(RepositoryModel.id == repository_id)
            )
            cleanup.commit()


def test_recovery_command_use_case_leaves_fresh_jobs_running(
    store: SqlAlchemyAnalysisJobStore, db_session: Session
) -> None:
    job = _save_running_job(store, db_session, heartbeat_at=_now())
    recovery = RecoverStaleRunningJobs(
        SessionRecovery(db_session),
        batch_size=BATCH,
        stale_threshold=THRESHOLD,
    )

    result = recovery.run()

    db_session.expunge_all()
    stored = store.get_by_id(job.id)
    assert job.id not in result.recovered
    assert stored is not None
    assert stored.status is AnalysisJobStatus.RUNNING
