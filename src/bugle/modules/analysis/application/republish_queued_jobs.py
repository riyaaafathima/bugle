import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from bugle.modules.analysis.application.dispatcher import AnalysisJobDispatcher

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class QueuedJobReservation(Protocol):
    """Reserve eligible queued jobs for a later publish.

    Implementations commit the reservation before returning so Redis
    publication happens outside the database transaction.
    """

    def reserve(
        self,
        *,
        now: datetime,
        grace_period: timedelta,
        cooldown: timedelta,
        limit: int,
    ) -> Sequence[UUID]: ...


@dataclass(frozen=True, slots=True)
class RepublishResult:
    reserved: tuple[UUID, ...]
    published: tuple[UUID, ...]
    failed: tuple[UUID, ...]


class RepublishQueuedJobs:
    """Republish queued analysis jobs whose Celery message may have been lost.

    Reservation records ``last_dispatched_at`` and commits first. Publication
    then happens job by job. A crash between those steps leaves the job queued
    until the cooldown expires. Publication failures are logged and never mark
    the job failed. Claiming remains the worker's responsibility.
    """

    def __init__(
        self,
        reservations: QueuedJobReservation,
        dispatcher: AnalysisJobDispatcher,
        *,
        batch_size: int,
        grace_period: timedelta,
        cooldown: timedelta,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._reservations = reservations
        self._dispatcher = dispatcher
        self._batch_size = batch_size
        self._grace_period = grace_period
        self._cooldown = cooldown
        self._clock = clock

    def run(self) -> RepublishResult:
        reserved = tuple(
            self._reservations.reserve(
                now=self._clock(),
                grace_period=self._grace_period,
                cooldown=self._cooldown,
                limit=self._batch_size,
            )
        )
        published: list[UUID] = []
        failed: list[UUID] = []
        for job_id in reserved:
            try:
                self._dispatcher.dispatch(job_id)
            except Exception:
                failed.append(job_id)
                logger.exception(
                    "Failed to republish analysis job %s; job remains queued",
                    job_id,
                )
                continue
            published.append(job_id)
            logger.info("Republished analysis job %s", job_id)
        return RepublishResult(
            reserved=reserved,
            published=tuple(published),
            failed=tuple(failed),
        )
