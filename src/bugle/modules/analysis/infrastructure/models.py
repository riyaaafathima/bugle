from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

# Registers the "repositories" table that the foreign key below references.
import bugle.modules.repository.infrastructure.models  # noqa: F401
from bugle.infrastructure.database import Base
from bugle.modules.analysis.domain import AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.domain.analysis_job import (
    COMMIT_SHA_MAX_LENGTH,
    ERROR_CODE_MAX_LENGTH,
    ERROR_MESSAGE_MAX_LENGTH,
)

ACTIVE_JOB_INDEX = "uq_analysis_jobs_active_repository"
OUTBOX_JOB_UNIQUE = "uq_analysis_job_outbox_analysis_job_id"
OUTBOX_UNPUBLISHED_INDEX = "ix_analysis_job_outbox_unpublished"
OUTBOX_LAST_ERROR_MAX_LENGTH = 1000


def _values(enum: type[AnalysisJobStatus] | type[AnalysisStage]) -> list[str]:
    return [member.value for member in enum]


class AnalysisJobModel(Base):
    __tablename__ = "analysis_jobs"
    __table_args__ = (
        CheckConstraint("attempt >= 0", name="ck_analysis_jobs_attempt_non_negative"),
        CheckConstraint(
            "(status IN ('succeeded', 'failed')) = (finished_at IS NOT NULL)",
            name="ck_analysis_jobs_finished_at_matches_status",
        ),
        CheckConstraint(
            "status <> 'running' OR (started_at IS NOT NULL AND stage IS NOT NULL)",
            name="ck_analysis_jobs_running_has_started",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "repositories.id",
            ondelete="CASCADE",
            name="fk_analysis_jobs_repository_id_repositories",
        )
    )
    status: Mapped[AnalysisJobStatus] = mapped_column(
        Enum(
            AnalysisJobStatus,
            name="analysis_job_status",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=_values,
        )
    )
    stage: Mapped[AnalysisStage | None] = mapped_column(
        Enum(
            AnalysisStage,
            name="analysis_stage",
            native_enum=False,
            create_constraint=True,
            length=32,
            values_callable=_values,
        )
    )
    attempt: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    commit_sha: Mapped[str | None] = mapped_column(String(COMMIT_SHA_MAX_LENGTH))
    error_code: Mapped[str | None] = mapped_column(String(ERROR_CODE_MAX_LENGTH))
    error_message: Mapped[str | None] = mapped_column(String(ERROR_MESSAGE_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index(
    "ix_analysis_jobs_repository_id_created_at",
    AnalysisJobModel.repository_id,
    AnalysisJobModel.created_at.desc(),
)
Index(
    ACTIVE_JOB_INDEX,
    AnalysisJobModel.repository_id,
    unique=True,
    postgresql_where=text("status IN ('queued', 'running')"),
)


class AnalysisJobOutboxModel(Base):
    """Durable intent to dispatch one analysis job.

    ``published_at IS NULL`` means the event is still pending. Deleting the
    analysis job cascades to this row, matching graph-snapshot foreign keys.
    """

    __tablename__ = "analysis_job_outbox"
    __table_args__ = (
        UniqueConstraint("analysis_job_id", name=OUTBOX_JOB_UNIQUE),
        CheckConstraint(
            "attempts >= 0",
            name="ck_analysis_job_outbox_attempts_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    analysis_job_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "analysis_jobs.id",
            ondelete="CASCADE",
            name="fk_analysis_job_outbox_analysis_job_id_analysis_jobs",
        )
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(OUTBOX_LAST_ERROR_MAX_LENGTH))


Index(
    OUTBOX_UNPUBLISHED_INDEX,
    AnalysisJobOutboxModel.next_attempt_at,
    AnalysisJobOutboxModel.created_at,
    AnalysisJobOutboxModel.id,
    postgresql_where=text("published_at IS NULL"),
)
