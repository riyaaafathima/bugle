import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from uuid import UUID

logger = logging.getLogger(__name__)


class StaleRunningJobRecovery(Protocol):
    """Fail eligible stale running jobs in one committed transaction."""

    def recover(
        self,
        *,
        stale_threshold: timedelta,
        limit: int,
    ) -> Sequence[UUID]: ...


@dataclass(frozen=True, slots=True)
class RecoverStaleRunningJobsResult:
    recovered: tuple[UUID, ...]


class RecoverStaleRunningJobs:
    """Mark stale running analysis jobs failed after a worker stops heartbeating.

    Recovery commits the ``worker_lost`` transition and leaves any leftover
    workspace in place. The original runner still owns that directory and
    removes it when its analysis scope ends. A later analysis uses a new job
    ID and therefore a separate workspace. Recovery never deletes, reuses or
    recreates a workspace, because the previous worker may still be alive.
    """

    def __init__(
        self,
        recovery: StaleRunningJobRecovery,
        *,
        batch_size: int,
        stale_threshold: timedelta,
    ) -> None:
        self._recovery = recovery
        self._batch_size = batch_size
        self._stale_threshold = stale_threshold

    def run(self) -> RecoverStaleRunningJobsResult:
        recovered = tuple(
            self._recovery.recover(
                stale_threshold=self._stale_threshold,
                limit=self._batch_size,
            )
        )
        for job_id in recovered:
            logger.info(
                "Recovered stale running analysis job %s; leaving workspace "
                "for deferred owner cleanup",
                job_id,
            )
        return RecoverStaleRunningJobsResult(recovered=recovered)
