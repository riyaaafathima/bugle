from datetime import datetime
from typing import Protocol
from uuid import UUID


class AnalysisJobOutboxStore(Protocol):
    """Persistence port for analysis-job dispatch intent.

    Implementations flush but never commit; the caller owns the transaction.
    """

    def add_pending(self, analysis_job_id: UUID, *, created_at: datetime) -> None:
        """Insert one pending outbox record for ``analysis_job_id``.

        The new record is unpublished, with zero attempts and no retry
        timestamp or error. Integrity errors surface to the caller.
        """
        ...
