from typing import Protocol
from uuid import UUID


class AnalysisJobDispatcher(Protocol):
    """Publishes a persisted analysis job for background execution.

    Callers must commit the job before dispatching. Implementations receive the
    job identifier only; they do not load or mutate job state.
    """

    def dispatch(self, job_id: UUID) -> None:
        """Enqueue ``job_id`` for a worker.

        Raises the underlying broker error if publication fails. A failed
        dispatch must not change the job's stored status.
        """
        ...
