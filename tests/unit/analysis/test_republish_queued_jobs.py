import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from bugle.modules.analysis.application.republish_queued_jobs import (
    RepublishQueuedJobs,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
GRACE = timedelta(seconds=60)
COOLDOWN = timedelta(seconds=300)


class FakeReservation:
    def __init__(self, job_ids: tuple[UUID, ...]) -> None:
        self.job_ids = job_ids
        self.calls: list[dict[str, object]] = []

    def reserve(
        self,
        *,
        now: datetime,
        grace_period: timedelta,
        cooldown: timedelta,
        limit: int,
    ) -> tuple[UUID, ...]:
        self.calls.append(
            {
                "now": now,
                "grace_period": grace_period,
                "cooldown": cooldown,
                "limit": limit,
            }
        )
        return self.job_ids


class FakeDispatcher:
    def __init__(self) -> None:
        self.calls: list[UUID] = []
        self.errors: dict[UUID, Exception] = {}

    def dispatch(self, job_id: UUID) -> None:
        self.calls.append(job_id)
        error = self.errors.get(job_id)
        if error is not None:
            raise error


def _republisher(
    reservation: FakeReservation,
    dispatcher: FakeDispatcher,
    *,
    batch_size: int = 50,
) -> RepublishQueuedJobs:
    return RepublishQueuedJobs(
        reservation,
        dispatcher,
        batch_size=batch_size,
        grace_period=GRACE,
        cooldown=COOLDOWN,
        clock=lambda: NOW,
    )


def test_republisher_reserves_then_publishes_only_job_ids() -> None:
    job_id = uuid4()
    reservation = FakeReservation((job_id,))
    dispatcher = FakeDispatcher()

    result = _republisher(reservation, dispatcher, batch_size=7).run()

    assert reservation.calls == [
        {
            "now": NOW,
            "grace_period": GRACE,
            "cooldown": COOLDOWN,
            "limit": 7,
        }
    ]
    assert dispatcher.calls == [job_id]
    assert result.reserved == (job_id,)
    assert result.published == (job_id,)
    assert result.failed == ()


def test_publication_failure_does_not_stop_later_jobs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    failed_id = uuid4()
    published_id = uuid4()
    reservation = FakeReservation((failed_id, published_id))
    dispatcher = FakeDispatcher()
    dispatcher.errors[failed_id] = ConnectionError("redis unavailable")

    with caplog.at_level(logging.INFO):
        result = _republisher(reservation, dispatcher).run()

    assert dispatcher.calls == [failed_id, published_id]
    assert result.published == (published_id,)
    assert result.failed == (failed_id,)
    assert any(
        "Failed to republish analysis job" in record.getMessage()
        and str(failed_id) in record.getMessage()
        and record.exc_info is not None
        for record in caplog.records
    )
    assert any(
        "Republished analysis job" in record.getMessage()
        and str(published_id) in record.getMessage()
        for record in caplog.records
    )


def test_empty_reservation_publishes_nothing() -> None:
    reservation = FakeReservation(())
    dispatcher = FakeDispatcher()

    result = _republisher(reservation, dispatcher).run()

    assert dispatcher.calls == []
    assert result.reserved == ()
    assert result.published == ()
    assert result.failed == ()
