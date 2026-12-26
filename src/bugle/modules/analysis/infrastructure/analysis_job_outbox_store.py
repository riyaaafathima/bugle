from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from bugle.modules.analysis.infrastructure.models import AnalysisJobOutboxModel


class SqlAlchemyAnalysisJobOutboxStore:
    """Persists pending analysis dispatch intent on a caller-owned Session.

    Methods flush so database errors surface immediately, but never commit:
    the caller decides when the unit of work is committed or rolled back.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_pending(self, analysis_job_id: UUID, *, created_at: datetime) -> None:
        self._session.add(
            AnalysisJobOutboxModel(
                id=uuid4(),
                analysis_job_id=analysis_job_id,
                created_at=created_at,
                published_at=None,
                attempts=0,
                next_attempt_at=None,
                last_error=None,
            )
        )
        self._session.flush()
