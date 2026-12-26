from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bugle.modules.analysis.application.exceptions import ActiveAnalysisJobExistsError
from bugle.modules.analysis.application.failures import WORKER_LOST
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

    def heartbeat(self, job_id: UUID, *, now: datetime) -> bool:
        # Conditional UPDATE: only a running row matches, so a heartbeat cannot
        # resurrect a terminal job or change lifecycle fields.
        statement = (
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.status == AnalysisJobStatus.RUNNING,
            )
            .values(
                heartbeat_at=func.greatest(
                    now,
                    AnalysisJobModel.heartbeat_at,
                    AnalysisJobModel.started_at,
                    AnalysisJobModel.created_at,
                ),
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self._session.execute(statement)
        return result.rowcount == 1

    def enter_stage(self, job_id: UUID, stage: AnalysisStage, *, now: datetime) -> bool:
        statement = (
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.status == AnalysisJobStatus.RUNNING,
            )
            .values(
                stage=stage,
                heartbeat_at=func.greatest(
                    now,
                    AnalysisJobModel.heartbeat_at,
                    AnalysisJobModel.started_at,
                    AnalysisJobModel.created_at,
                ),
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self._session.execute(statement)
        return result.rowcount == 1

    def succeed(self, job_id: UUID, *, commit_sha: str, now: datetime) -> bool:
        statement = (
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.status == AnalysisJobStatus.RUNNING,
            )
            .values(
                status=AnalysisJobStatus.SUCCEEDED,
                commit_sha=commit_sha,
                finished_at=func.greatest(
                    now,
                    AnalysisJobModel.started_at,
                    AnalysisJobModel.created_at,
                ),
            )
            .execution_options(synchronize_session="fetch")
        )
        result = self._session.execute(statement)
        return result.rowcount == 1

    def fail(
        self,
        job_id: UUID,
        *,
        error_code: str,
        error_message: str,
        now: datetime,
    ) -> bool:
        # Queued jobs stay eligible: domain fail() and the runner already allow
        # an active job that never started to be closed as failed.
        statement = (
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id == job_id,
                AnalysisJobModel.status.in_(ACTIVE_STATUSES),
            )
            .values(
                status=AnalysisJobStatus.FAILED,
                error_code=error_code,
                error_message=error_message,
                finished_at=func.greatest(
                    now,
                    AnalysisJobModel.started_at,
                    AnalysisJobModel.created_at,
                ),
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

    def record_dispatch_attempt(self, job_id: UUID, *, now: datetime) -> None:
        """Record that a dispatch was attempted, without changing job status."""
        statement = (
            update(AnalysisJobModel)
            .where(AnalysisJobModel.id == job_id)
            .values(
                last_dispatched_at=func.greatest(now, AnalysisJobModel.created_at),
            )
            .execution_options(synchronize_session="fetch")
        )
        self._session.execute(statement)

    def reserve_queued_for_republish(
        self,
        *,
        now: datetime,
        grace_period: timedelta,
        cooldown: timedelta,
        limit: int,
    ) -> Sequence[UUID]:
        """Lock eligible queued jobs and stamp a dispatch attempt.

        Uses ``FOR UPDATE SKIP LOCKED`` so concurrent republishers do not
        reserve the same rows. Status is left unchanged.
        """
        eligible = (
            select(AnalysisJobModel.id)
            .where(
                AnalysisJobModel.status == AnalysisJobStatus.QUEUED,
                AnalysisJobModel.created_at <= now - grace_period,
                or_(
                    AnalysisJobModel.last_dispatched_at.is_(None),
                    AnalysisJobModel.last_dispatched_at <= now - cooldown,
                ),
            )
            .order_by(AnalysisJobModel.created_at, AnalysisJobModel.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        job_ids = tuple(self._session.scalars(eligible))
        if not job_ids:
            return ()
        self._session.execute(
            update(AnalysisJobModel)
            .where(
                AnalysisJobModel.id.in_(job_ids),
                AnalysisJobModel.status == AnalysisJobStatus.QUEUED,
            )
            .values(
                last_dispatched_at=func.greatest(now, AnalysisJobModel.created_at),
            )
            .execution_options(synchronize_session="fetch")
        )
        return job_ids

    def recover_stale_running(
        self,
        *,
        stale_threshold: timedelta,
        limit: int,
    ) -> Sequence[UUID]:
        """Fail a bounded batch of stale running jobs.

        Eligibility uses PostgreSQL ``now()``: a running job is stale when
        ``heartbeat_at`` is older than ``stale_threshold``, or when
        ``heartbeat_at`` is null. Null heartbeats are eligible because the job
        cannot demonstrate liveness; ``started_at`` is not used as a substitute.

        Rows are locked with ``FOR UPDATE SKIP LOCKED``. The subsequent update
        rechecks running status and staleness so a concurrent heartbeat, stage
        change or completion cannot be overwritten, and two recovery processes
        cannot fail the same job.
        """
        stale_before = func.now() - stale_threshold
        stale_heartbeat = or_(
            AnalysisJobModel.heartbeat_at.is_(None),
            AnalysisJobModel.heartbeat_at < stale_before,
        )
        eligible = (
            select(AnalysisJobModel.id)
            .where(
                AnalysisJobModel.status == AnalysisJobStatus.RUNNING,
                stale_heartbeat,
            )
            .order_by(
                AnalysisJobModel.heartbeat_at.asc().nulls_first(),
                AnalysisJobModel.id,
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        job_ids = tuple(self._session.scalars(eligible))
        if not job_ids:
            return ()
        recovered = tuple(
            self._session.scalars(
                update(AnalysisJobModel)
                .where(
                    AnalysisJobModel.id.in_(job_ids),
                    AnalysisJobModel.status == AnalysisJobStatus.RUNNING,
                    stale_heartbeat,
                )
                .values(
                    status=AnalysisJobStatus.FAILED,
                    error_code=WORKER_LOST.code,
                    error_message=WORKER_LOST.message,
                    finished_at=func.greatest(
                        func.now(),
                        AnalysisJobModel.started_at,
                        AnalysisJobModel.created_at,
                    ),
                )
                .returning(AnalysisJobModel.id)
                .execution_options(synchronize_session="fetch")
            )
        )
        recovered_ids = set(recovered)
        return tuple(job_id for job_id in job_ids if job_id in recovered_ids)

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
