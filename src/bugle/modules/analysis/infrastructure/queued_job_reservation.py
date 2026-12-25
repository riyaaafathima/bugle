from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.infrastructure.analysis_job_store import (
    SqlAlchemyAnalysisJobStore,
)


class SqlAlchemyQueuedJobReservation:
    """Reserve queued jobs in one short committed transaction."""

    def __init__(self, session_factory: sessionmaker[Session] | None = None) -> None:
        self._session_factory = session_factory

    def reserve(
        self,
        *,
        now: datetime,
        grace_period: timedelta,
        cooldown: timedelta,
        limit: int,
    ) -> Sequence[UUID]:
        with session_scope(self._session_factory) as session:
            return SqlAlchemyAnalysisJobStore(session).reserve_queued_for_republish(
                now=now,
                grace_period=grace_period,
                cooldown=cooldown,
                limit=limit,
            )
