from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.analysis.application import ActiveAnalysisJobExistsError
from bugle.modules.analysis.domain import AnalysisJob, AnalysisStage
from bugle.modules.analysis.infrastructure import (
    ACTIVE_JOB_INDEX,
    AnalysisJobModel,
    SqlAlchemyAnalysisJobStore,
)
from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore

BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
COMMIT_SHA = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyAnalysisJobStore:
    return SqlAlchemyAnalysisJobStore(db_session)


@pytest.fixture
def repository_id(db_session: Session) -> UUID:
    return _create_repository(db_session)


def _create_repository(session: Session) -> UUID:
    repository = Repository(
        name="project", remote_url=f"https://github.com/example/{uuid4().hex}.git"
    )
    SqlAlchemyRepositoryStore(session).save(repository)
    return repository.id


def _finished_job(
    repository_id: UUID, *, minutes: int, failed: bool = False
) -> AnalysisJob:
    created = BASE_TIME + timedelta(minutes=minutes)
    job = AnalysisJob(repository_id=repository_id, created_at=created).start(
        now=created + timedelta(seconds=1)
    )
    finished = created + timedelta(seconds=30)
    if failed:
        return job.fail(
            error_code="clone_failed",
            error_message="Failed to clone the repository.",
            now=finished,
        )
    return job.succeed(now=finished)


def _job_count(session: Session, repository_id: UUID) -> int:
    return session.scalar(
        select(func.count())
        .select_from(AnalysisJobModel)
        .where(AnalysisJobModel.repository_id == repository_id)
    )


def _insert_raw(session: Session, repository_id: UUID, **columns: object) -> None:
    row: dict[str, object] = {
        "id": uuid4(),
        "repository_id": repository_id,
        "status": "queued",
        "stage": None,
        "attempt": 0,
        "created_at": BASE_TIME,
        "started_at": None,
        "finished_at": None,
    }
    row.update(columns)
    session.execute(
        text(
            "INSERT INTO analysis_jobs "
            "(id, repository_id, status, stage, attempt, created_at, "
            "started_at, finished_at) VALUES (:id, :repository_id, :status, "
            ":stage, :attempt, :created_at, :started_at, :finished_at)"
        ),
        row,
    )


class TestSaveAndRetrieve:
    def test_save_then_get_by_id_round_trips_every_field(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        job = (
            AnalysisJob(repository_id=repository_id, created_at=BASE_TIME)
            .start(now=BASE_TIME + timedelta(seconds=1))
            .record_commit(COMMIT_SHA)
            .enter_stage(AnalysisStage.PARSING, now=BASE_TIME + timedelta(seconds=2))
            .fail(
                error_code="internal_error",
                error_message="Parsing failed.",
                now=BASE_TIME + timedelta(seconds=3),
            )
        )
        job = AnalysisJob(
            repository_id=job.repository_id,
            id=job.id,
            status=job.status,
            stage=job.stage,
            attempt=job.attempt,
            commit_sha=job.commit_sha,
            error_code=job.error_code,
            error_message=job.error_message,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            heartbeat_at=job.heartbeat_at,
            last_dispatched_at=BASE_TIME + timedelta(seconds=1),
        )

        store.save(job)
        db_session.expunge_all()
        found = store.get_by_id(job.id)

        assert found == job
        assert found is not None
        assert found.created_at.tzinfo is UTC

    def test_get_by_id_returns_none_when_missing(
        self, store: SqlAlchemyAnalysisJobStore
    ) -> None:
        assert store.get_by_id(uuid4()) is None

    def test_save_updates_existing_job(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        queued = AnalysisJob(repository_id=repository_id)
        store.save(queued)

        running = queued.start()
        store.save(running)
        db_session.expunge_all()

        assert store.get_by_id(queued.id) == running
        assert _job_count(db_session, repository_id) == 1

    def test_store_does_not_commit(
        self, store: SqlAlchemyAnalysisJobStore, repository_id: UUID
    ) -> None:
        job = AnalysisJob(repository_id=repository_id)

        store.save(job)

        with get_session_factory()() as other_session:
            assert other_session.get(AnalysisJobModel, job.id) is None


class TestActiveLookup:
    @pytest.mark.parametrize("start", [False, True], ids=["queued", "running"])
    def test_returns_the_active_job(
        self,
        store: SqlAlchemyAnalysisJobStore,
        repository_id: UUID,
        start: bool,
    ) -> None:
        store.save(_finished_job(repository_id, minutes=0))
        active = AnalysisJob(repository_id=repository_id)
        if start:
            active = active.start()
        store.save(active)

        assert store.get_active_by_repository_id(repository_id) == active

    def test_returns_none_when_only_terminal_jobs_exist(
        self, store: SqlAlchemyAnalysisJobStore, repository_id: UUID
    ) -> None:
        store.save(_finished_job(repository_id, minutes=0))
        store.save(_finished_job(repository_id, minutes=1, failed=True))

        assert store.get_active_by_repository_id(repository_id) is None

    def test_ignores_other_repositories(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        store.save(AnalysisJob(repository_id=_create_repository(db_session)))

        assert store.get_active_by_repository_id(repository_id) is None


class TestLatestLookup:
    def test_returns_most_recently_created_job(
        self, store: SqlAlchemyAnalysisJobStore, repository_id: UUID
    ) -> None:
        store.save(_finished_job(repository_id, minutes=0))
        newest = AnalysisJob(
            repository_id=repository_id, created_at=BASE_TIME + timedelta(minutes=5)
        )
        store.save(newest)
        store.save(_finished_job(repository_id, minutes=2, failed=True))

        assert store.get_latest_by_repository_id(repository_id) == newest

    def test_returns_none_without_jobs(
        self, store: SqlAlchemyAnalysisJobStore, repository_id: UUID
    ) -> None:
        assert store.get_latest_by_repository_id(repository_id) is None


class TestOneActiveJobPerRepository:
    def test_rejects_second_active_job(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        first = AnalysisJob(repository_id=repository_id).start()
        store.save(first)

        with (
            pytest.raises(ActiveAnalysisJobExistsError) as exc_info,
            db_session.begin_nested(),
        ):
            store.save(AnalysisJob(repository_id=repository_id))

        assert exc_info.value.repository_id == repository_id
        assert isinstance(exc_info.value.__cause__, IntegrityError)
        assert store.get_active_by_repository_id(repository_id) == first
        assert _job_count(db_session, repository_id) == 1

    def test_database_rejects_second_active_row_without_the_store(
        self, db_session: Session, repository_id: UUID
    ) -> None:
        _insert_raw(db_session, repository_id, status="queued")

        with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
            _insert_raw(db_session, repository_id, status="queued")

        assert exc_info.value.orig.diag.constraint_name == ACTIVE_JOB_INDEX  # type: ignore[union-attr]

    def test_allows_many_terminal_jobs_alongside_one_active_job(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        for minutes in range(3):
            store.save(_finished_job(repository_id, minutes=minutes))
        store.save(_finished_job(repository_id, minutes=3, failed=True))
        store.save(AnalysisJob(repository_id=repository_id))

        assert _job_count(db_session, repository_id) == 5

    def test_allows_a_new_active_job_once_the_previous_one_finishes(
        self, store: SqlAlchemyAnalysisJobStore, repository_id: UUID
    ) -> None:
        first = AnalysisJob(repository_id=repository_id).start()
        store.save(first)
        store.save(first.succeed())

        second = AnalysisJob(repository_id=repository_id)
        store.save(second)

        assert store.get_active_by_repository_id(repository_id) == second

    def test_different_repositories_each_get_an_active_job(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        other_repository_id = _create_repository(db_session)

        store.save(AnalysisJob(repository_id=repository_id))
        store.save(AnalysisJob(repository_id=other_repository_id))

        assert store.get_active_by_repository_id(repository_id) is not None
        assert store.get_active_by_repository_id(other_repository_id) is not None


class TestDatabaseConstraints:
    def test_deleting_repository_cascades_to_its_jobs(
        self,
        store: SqlAlchemyAnalysisJobStore,
        db_session: Session,
        repository_id: UUID,
    ) -> None:
        store.save(_finished_job(repository_id, minutes=0))
        store.save(AnalysisJob(repository_id=repository_id))
        assert _job_count(db_session, repository_id) == 2

        assert SqlAlchemyRepositoryStore(db_session).delete(repository_id) is True

        assert _job_count(db_session, repository_id) == 0

    def test_job_requires_an_existing_repository(
        self, store: SqlAlchemyAnalysisJobStore, db_session: Session
    ) -> None:
        with pytest.raises(IntegrityError), db_session.begin_nested():
            store.save(AnalysisJob(repository_id=uuid4()))

    @pytest.mark.parametrize(
        ("columns", "constraint"),
        [
            ({"status": "pending"}, "analysis_job_status"),
            ({"stage": "compiling"}, "analysis_stage"),
            ({"attempt": -1}, "ck_analysis_jobs_attempt_non_negative"),
            ({"status": "succeeded"}, "ck_analysis_jobs_finished_at_matches_status"),
            ({"status": "failed"}, "ck_analysis_jobs_finished_at_matches_status"),
            (
                {"status": "queued", "finished_at": BASE_TIME},
                "ck_analysis_jobs_finished_at_matches_status",
            ),
            (
                {"status": "running", "stage": "cloning"},
                "ck_analysis_jobs_running_has_started",
            ),
        ],
        ids=[
            "invalid-status",
            "invalid-stage",
            "negative-attempt",
            "succeeded-without-finished-at",
            "failed-without-finished-at",
            "queued-with-finished-at",
            "running-without-started-at",
        ],
    )
    def test_check_constraints_reject_invalid_rows(
        self,
        db_session: Session,
        repository_id: UUID,
        columns: dict[str, object],
        constraint: str,
    ) -> None:
        with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
            _insert_raw(db_session, repository_id, **columns)

        assert exc_info.value.orig.diag.constraint_name == constraint  # type: ignore[union-attr]

    def test_partial_unique_index_exists_in_database(self, db_session: Session) -> None:
        definition = db_session.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = :name"),
            {"name": ACTIVE_JOB_INDEX},
        )

        assert definition is not None
        assert "CREATE UNIQUE INDEX" in definition
        assert "(repository_id)" in definition
        assert "WHERE" in definition
        assert "queued" in definition and "running" in definition
