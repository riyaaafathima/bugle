from datetime import datetime
from typing import Protocol
from uuid import UUID

from bugle.modules.analysis.domain import AnalysisJob


class AnalysisJobStore(Protocol):
    """Persistence port for analysis jobs.

    Implementations flush but never commit; the caller owns the transaction.
    """

    def save(self, job: AnalysisJob) -> None:
        """Insert or update a job.

        Raises ``ActiveAnalysisJobExistsError`` if saving would give the
        repository a second queued or running job. A failed save is undone on
        its own; the caller's transaction stays usable for further queries.
        """
        ...

    def claim(self, job_id: UUID, *, now: datetime) -> bool:
        """Atomically move a queued job to running at the cloning stage.

        Increments ``attempt`` and sets ``started_at`` and ``heartbeat_at``.
        Returns False, changing nothing, if the job is missing or not queued, so
        concurrent callers can never both claim the same job.
        """
        ...

    def heartbeat(self, job_id: UUID, *, now: datetime) -> bool:
        """Refresh ``heartbeat_at`` for a running job.

        Updates only ``heartbeat_at`` and never moves it backwards. Returns
        False, changing nothing, if the job is missing or not running.
        """
        ...

    def get_by_id(self, job_id: UUID) -> AnalysisJob | None: ...

    def get_active_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        """Return the repository's queued or running job, if any."""
        ...

    def get_latest_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        """Return the repository's most recently created job, if any."""
        ...
