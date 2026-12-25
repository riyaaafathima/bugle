from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus
from bugle.workers.analysis_tasks import EXECUTE_ANALYSIS_TASK, execute_analysis
from bugle.workers.celery_app import celery_app

CREATED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class FakeRunAnalysisJob:
    def __init__(self, result: AnalysisJob | None = None) -> None:
        self.result = result
        self.error: Exception | None = None
        self.calls: list[UUID] = []

    def run(self, job_id: UUID) -> AnalysisJob | None:
        self.calls.append(job_id)
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> FakeRunAnalysisJob:
    fake = FakeRunAnalysisJob()
    monkeypatch.setattr(
        "bugle.workers.analysis_tasks.build_run_analysis_job", lambda: fake
    )
    return fake


def _job(*, status: AnalysisJobStatus = AnalysisJobStatus.SUCCEEDED) -> AnalysisJob:
    job = AnalysisJob(repository_id=uuid4(), created_at=CREATED_AT)
    if status is AnalysisJobStatus.QUEUED:
        return job
    started = job.start(now=CREATED_AT)
    if status is AnalysisJobStatus.RUNNING:
        return started
    if status is AnalysisJobStatus.SUCCEEDED:
        return started.record_commit(
            "0123456789abcdef0123456789abcdef01234567"
        ).succeed(now=CREATED_AT)
    return started.fail(
        error_code="clone_failed",
        error_message="Failed to clone the repository.",
        now=CREATED_AT,
    )


def test_execute_analysis_is_registered_with_the_expected_name() -> None:
    assert EXECUTE_ANALYSIS_TASK == "bugle.workers.analysis_tasks.execute_analysis"
    assert EXECUTE_ANALYSIS_TASK in celery_app.tasks
    task = celery_app.tasks[EXECUTE_ANALYSIS_TASK]
    assert task.name == EXECUTE_ANALYSIS_TASK
    assert celery_app.conf.imports == ("bugle.workers.analysis_tasks",)
    assert celery_app.conf.task_default_queue == "analysis"
    queue_names = [queue.name for queue in celery_app.conf.task_queues]
    assert queue_names == ["analysis"]


def test_registered_task_uses_late_acks_and_rejects_on_worker_lost() -> None:
    task = celery_app.tasks[EXECUTE_ANALYSIS_TASK]

    assert task.acks_late is True
    assert task.reject_on_worker_lost is True
    assert task.acks_on_failure is True
    assert task.acks_on_timeout is True


def test_valid_uuid_is_delegated_to_run_analysis_job(
    runner: FakeRunAnalysisJob,
) -> None:
    job = _job()
    runner.result = job

    outcome = execute_analysis.run(str(job.id))

    assert runner.calls == [job.id]
    assert outcome == {
        "job_id": str(job.id),
        "outcome": "completed",
        "status": "succeeded",
    }


def test_unclaimable_job_is_treated_as_skipped(runner: FakeRunAnalysisJob) -> None:
    job_id = uuid4()
    runner.result = None

    outcome = execute_analysis.run(str(job_id))

    assert runner.calls == [job_id]
    assert outcome == {
        "job_id": str(job_id),
        "outcome": "skipped",
        "status": None,
    }


def test_invalid_uuid_does_not_run_analysis(runner: FakeRunAnalysisJob) -> None:
    with pytest.raises(ValueError):
        execute_analysis.run("not-a-uuid")

    assert runner.calls == []


def test_recorded_analysis_failure_is_a_completed_task_outcome(
    runner: FakeRunAnalysisJob,
) -> None:
    job = _job(status=AnalysisJobStatus.FAILED)
    runner.result = job

    outcome = execute_analysis.run(str(job.id))

    assert runner.calls == [job.id]
    assert outcome == {
        "job_id": str(job.id),
        "outcome": "completed",
        "status": "failed",
    }


def test_use_case_exception_propagates(runner: FakeRunAnalysisJob) -> None:
    job_id = uuid4()
    runner.error = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError, match="database unavailable"):
        execute_analysis.run(str(job_id))

    assert runner.calls == [job_id]


def test_task_does_not_enable_blanket_retries() -> None:
    task = celery_app.tasks[EXECUTE_ANALYSIS_TASK]

    assert not getattr(task, "autoretry_for", ())
