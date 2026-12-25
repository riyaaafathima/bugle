from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.domain import (
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStage,
    InvalidAnalysisJobError,
    InvalidAnalysisJobTransitionError,
)

REPOSITORY_ID = uuid4()
CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
COMMIT_SHA = "0123456789abcdef0123456789abcdef01234567"


def make_job(**overrides: object) -> AnalysisJob:
    fields: dict[str, object] = {
        "repository_id": REPOSITORY_ID,
        "created_at": CREATED_AT,
    }
    fields.update(overrides)
    return AnalysisJob(**fields)  # type: ignore[arg-type]


def running_job(**overrides: object) -> AnalysisJob:
    fields: dict[str, object] = {
        "status": AnalysisJobStatus.RUNNING,
        "stage": AnalysisStage.CLONING,
        "attempt": 1,
        "started_at": CREATED_AT + timedelta(seconds=1),
        "heartbeat_at": CREATED_AT + timedelta(seconds=1),
    }
    fields.update(overrides)
    return make_job(**fields)


class TestCreation:
    def test_new_job_is_queued_with_defaults(self) -> None:
        job = AnalysisJob(repository_id=REPOSITORY_ID)

        assert isinstance(job.id, UUID)
        assert job.repository_id == REPOSITORY_ID
        assert job.status is AnalysisJobStatus.QUEUED
        assert job.stage is None
        assert job.attempt == 0
        assert job.commit_sha is None
        assert job.error_code is None
        assert job.error_message is None
        assert job.created_at.tzinfo is UTC
        assert job.started_at is None
        assert job.finished_at is None
        assert job.heartbeat_at is None
        assert job.last_dispatched_at is None
        assert job.is_active
        assert not job.is_terminal

    def test_separate_jobs_get_distinct_ids(self) -> None:
        assert make_job().id != make_job().id

    def test_coerces_string_status_and_stage(self) -> None:
        job = running_job(status="running", stage="parsing")

        assert job.status is AnalysisJobStatus.RUNNING
        assert job.stage is AnalysisStage.PARSING

    def test_normalizes_timestamps_to_utc(self) -> None:
        ist = timezone(timedelta(hours=5, minutes=30))

        job = make_job(
            created_at=datetime(2026, 1, 1, 17, 30, tzinfo=ist),
            last_dispatched_at=datetime(2026, 1, 1, 17, 31, tzinfo=ist),
        )

        assert job.created_at == CREATED_AT
        assert job.created_at.tzinfo is UTC
        assert job.last_dispatched_at == CREATED_AT + timedelta(minutes=1)
        assert job.last_dispatched_at.tzinfo is UTC

    def test_is_immutable(self) -> None:
        job = make_job()

        with pytest.raises(FrozenInstanceError):
            job.status = AnalysisJobStatus.RUNNING  # type: ignore[misc]


class TestValidation:
    @pytest.mark.parametrize("status", ["pending", "done", "", None])
    def test_rejects_invalid_status(self, status: object) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="status"):
            make_job(status=status)

    @pytest.mark.parametrize("stage", ["cloned", "graph", ""])
    def test_rejects_invalid_stage(self, stage: object) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="stage"):
            make_job(stage=stage)

    @pytest.mark.parametrize("attempt", [-1, 1.5, True, "1", None])
    def test_rejects_invalid_attempt(self, attempt: object) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="attempt"):
            make_job(attempt=attempt)

    @pytest.mark.parametrize(
        ("status", "extra"),
        [
            (AnalysisJobStatus.SUCCEEDED, {}),
            (
                AnalysisJobStatus.FAILED,
                {"error_code": "clone_failed", "error_message": "Clone failed."},
            ),
        ],
    )
    def test_terminal_status_requires_finished_at(
        self, status: AnalysisJobStatus, extra: dict[str, str]
    ) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="requires finished_at"):
            make_job(status=status, **extra)

    @pytest.mark.parametrize("status", ["queued", "running"])
    def test_active_status_rejects_finished_at(self, status: str) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="must not have finished_at"):
            running_job(status=status, finished_at=CREATED_AT + timedelta(minutes=1))

    def test_running_requires_started_at_and_stage(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="running job requires"):
            running_job(started_at=None)
        with pytest.raises(InvalidAnalysisJobError, match="running job requires"):
            running_job(stage=None)

    def test_failed_requires_error_details(self) -> None:
        with pytest.raises(
            InvalidAnalysisJobError, match="error_code and error_message"
        ):
            make_job(
                status=AnalysisJobStatus.FAILED,
                finished_at=CREATED_AT,
                error_code="clone_failed",
            )

    def test_non_failed_job_rejects_error_details(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="Only failed jobs"):
            make_job(error_code="clone_failed", error_message="Clone failed.")

    @pytest.mark.parametrize("error_code", ["Clone Failed", "clone-failed", "x" * 65])
    def test_rejects_malformed_error_code(self, error_code: str) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="error_code"):
            make_job(
                status=AnalysisJobStatus.FAILED,
                finished_at=CREATED_AT,
                error_code=error_code,
                error_message="Clone failed.",
            )

    @pytest.mark.parametrize("error_message", ["", "x" * 1001])
    def test_rejects_invalid_error_message_length(self, error_message: str) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="error_message"):
            make_job(
                status=AnalysisJobStatus.FAILED,
                finished_at=CREATED_AT,
                error_code="clone_failed",
                error_message=error_message,
            )

    @pytest.mark.parametrize("sha", [COMMIT_SHA, "a" * 64])
    def test_accepts_sha1_and_sha256_commit_ids(self, sha: str) -> None:
        assert running_job(commit_sha=sha).commit_sha == sha

    @pytest.mark.parametrize("sha", ["abc123", COMMIT_SHA.upper(), "g" * 40])
    def test_rejects_malformed_commit_sha(self, sha: str) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="commit_sha"):
            running_job(commit_sha=sha)

    def test_rejects_naive_timestamps(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="timezone-aware"):
            make_job(created_at=datetime(2026, 1, 1, 12, 0))

    def test_rejects_finish_before_start(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="finished_at"):
            running_job(
                status=AnalysisJobStatus.SUCCEEDED,
                finished_at=CREATED_AT,
            )

    def test_rejects_start_before_creation(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="started_at"):
            running_job(started_at=CREATED_AT - timedelta(seconds=1))

    def test_rejects_dispatch_before_creation(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="last_dispatched_at"):
            make_job(last_dispatched_at=CREATED_AT - timedelta(seconds=1))

    def test_rejects_naive_last_dispatched_at(self) -> None:
        with pytest.raises(InvalidAnalysisJobError, match="timezone-aware"):
            make_job(last_dispatched_at=datetime(2026, 1, 1, 12, 1))


class TestTransitions:
    def test_start_claims_a_queued_job(self) -> None:
        now = CREATED_AT + timedelta(seconds=5)

        job = make_job().start(now=now)

        assert job.status is AnalysisJobStatus.RUNNING
        assert job.stage is AnalysisStage.CLONING
        assert job.attempt == 1
        assert job.started_at == now
        assert job.heartbeat_at == now
        assert job.last_dispatched_at is None

    def test_transitions_return_new_instances(self) -> None:
        queued = make_job()

        running = queued.start()

        assert queued.status is AnalysisJobStatus.QUEUED
        assert running is not queued
        assert running.id == queued.id

    def test_running_job_progresses_and_succeeds(self) -> None:
        job = make_job().start(now=CREATED_AT + timedelta(seconds=1))
        job = job.record_commit(COMMIT_SHA)
        job = job.enter_stage(
            AnalysisStage.DISCOVERING_FILES, now=CREATED_AT + timedelta(seconds=2)
        )
        job = job.record_heartbeat(now=CREATED_AT + timedelta(seconds=3))
        job = job.succeed(now=CREATED_AT + timedelta(seconds=4))

        assert job.status is AnalysisJobStatus.SUCCEEDED
        assert job.stage is AnalysisStage.DISCOVERING_FILES
        assert job.commit_sha == COMMIT_SHA
        assert job.heartbeat_at == CREATED_AT + timedelta(seconds=3)
        assert job.finished_at == CREATED_AT + timedelta(seconds=4)
        assert job.is_terminal

    def test_fail_keeps_the_stage_where_it_failed(self) -> None:
        job = make_job().start().enter_stage(AnalysisStage.PARSING)

        failed = job.fail(error_code="internal_error", error_message="Parsing failed.")

        assert failed.status is AnalysisJobStatus.FAILED
        assert failed.stage is AnalysisStage.PARSING
        assert failed.error_code == "internal_error"
        assert failed.finished_at is not None

    def test_queued_job_can_fail_before_starting(self) -> None:
        failed = make_job().fail(
            error_code="dispatch_failed", error_message="Could not queue analysis."
        )

        assert failed.status is AnalysisJobStatus.FAILED
        assert failed.stage is None
        assert failed.started_at is None

    @pytest.mark.parametrize(
        "action",
        [
            lambda job: job.start(),
            lambda job: job.enter_stage(AnalysisStage.PARSING),
            lambda job: job.record_heartbeat(),
            lambda job: job.record_commit(COMMIT_SHA),
            lambda job: job.succeed(),
            lambda job: job.fail(error_code="x", error_message="y"),
        ],
    )
    def test_terminal_jobs_cannot_change(self, action) -> None:
        done = make_job().start().succeed()

        with pytest.raises(InvalidAnalysisJobTransitionError):
            action(done)

    def test_cannot_start_a_running_job(self) -> None:
        with pytest.raises(InvalidAnalysisJobTransitionError, match="running"):
            make_job().start().start()

    @pytest.mark.parametrize(
        "action",
        [
            lambda job: job.succeed(),
            lambda job: job.enter_stage(AnalysisStage.PARSING),
            lambda job: job.record_heartbeat(),
        ],
    )
    def test_queued_job_must_start_first(self, action) -> None:
        with pytest.raises(InvalidAnalysisJobTransitionError, match="queued"):
            action(make_job())
