from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.modules.analysis.application.exceptions import ActiveAnalysisJobExistsError
from bugle.modules.analysis.domain import (
    ACTIVE_STATUSES,
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStage,
)
from bugle.modules.analysis.infrastructure.mappers import to_entity, to_model
from bugle.modules.analysis.infrastructure.models import (
    ACTIVE_JOB_INDEX,
    AnalysisJobModel,
)


class SqlAlchemyAnalysisJobStore:
    """Persists AnalysisJob entities with a caller-owned SQLAlchemy Session.

    Methods flush so database errors surface immediately, but never commit:
    the caller decides when the unit of work is committed or rolled back.
    ``save`` runs inside a savepoint, so a failed write leaves the caller's
    transaction usable.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, job: AnalysisJob) -> None:
        try:
            with self._session.begin_nested():
                self._session.merge(to_model(job))
        except IntegrityError as exc:
            if _violated_constraint(exc) == ACTIVE_JOB_INDEX:
                raise ActiveAnalysisJobExistsError(job.repository_id) from exc
            raise

    def claim(self, job_id: UUID, *, now: datetime) -> bool:
        # One conditional UPDATE: concurrent claimers serialise on the row lock
        # and re-check the status, so at most one of them matches.
        statement = (
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.status == AnalysisJobStatus.QUEUED,
            )
            .values(
                status=AnalysisJobStatus.RUNNING,
                stage=AnalysisStage.CLONING,
                attempt=AnalysisJobModel.attempt + 1,
                # Never before created_at, which may come from another clock.
                started_at=func.greatest(now, AnalysisJobModel.created_at),
                heartbeat_at=func.greatest(now, AnalysisJobModel.created_at),
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self._session.execute(statement)
        return result.rowcount == 1

    def get_by_id(self, job_id: UUID) -> AnalysisJob | None:
        model = self._session.get(AnalysisJobModel, job_id)
        return to_entity(model) if model is not None else None

    def get_active_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        statement = select(AnalysisJobModel).where(
            AnalysisJobModel.repository_id == repository_id,
            AnalysisJobModel.status.in_(ACTIVE_STATUSES),
        )
        model = self._session.scalars(statement).one_or_none()
        return to_entity(model) if model is not None else None

    def get_latest_by_repository_id(self, repository_id: UUID) -> AnalysisJob | None:
        statement = (
            select(AnalysisJobModel)
            .where(AnalysisJobModel.repository_id == repository_id)
            .order_by(AnalysisJobModel.created_at.desc(), AnalysisJobModel.id.desc())
            .limit(1)
        )
        model = self._session.scalars(statement).first()
        return to_entity(model) if model is not None else None


def _violated_constraint(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
