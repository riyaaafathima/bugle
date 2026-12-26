import logging
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.application.recover_stale_running_jobs import (
    RecoverStaleRunningJobs,
)

THRESHOLD = timedelta(seconds=1800)


class FakeRecovery:
    def __init__(self, job_ids: tuple[UUID, ...]) -> None:
        self.job_ids = job_ids
        self.calls: list[dict[str, object]] = []

    def recover(
        self,
        *,
        stale_threshold: timedelta,
        limit: int,
    ) -> tuple[UUID, ...]:
        self.calls.append({"stale_threshold": stale_threshold, "limit": limit})
        return self.job_ids


def _recovery(
    recovery: FakeRecovery,
    *,
    batch_size: int = 50,
) -> RecoverStaleRunningJobs:
    return RecoverStaleRunningJobs(
        recovery,
        batch_size=batch_size,
        stale_threshold=THRESHOLD,
    )


def test_recovery_fails_jobs_without_touching_workspaces(
    caplog: pytest.LogCaptureFixture,
) -> None:
    job_id = uuid4()
    recovery = FakeRecovery((job_id,))

    with caplog.at_level(logging.INFO):
        result = _recovery(recovery, batch_size=7).run()

    assert recovery.calls == [{"stale_threshold": THRESHOLD, "limit": 7}]
    assert result.recovered == (job_id,)
    assert any(
        "Recovered stale running analysis job" in record.getMessage()
        and str(job_id) in record.getMessage()
        and "leaving workspace" in record.getMessage()
        for record in caplog.records
    )


def test_empty_recovery_reports_nothing() -> None:
    recovery = FakeRecovery(())

    result = _recovery(recovery).run()

    assert result.recovered == ()
