from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.infrastructure.analysis_job_store import (
    SqlAlchemyAnalysisJobStore,
)


class SqlAlchemyStaleRunningJobRecovery:
    """Recover stale running jobs in one short committed transaction."""

    def __init__(self, session_factory: sessionmaker[Session] | None = None) -> None:
        self._session_factory = session_factory

    def recover(
        self,
        *,
        stale_threshold: timedelta,
        limit: int,
    ) -> Sequence[UUID]:
        with session_scope(self._session_factory) as session:
            return SqlAlchemyAnalysisJobStore(session).recover_stale_running(
                stale_threshold=stale_threshold,
                limit=limit,
            )
