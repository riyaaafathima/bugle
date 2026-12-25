import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_db
from bugle.modules.analysis.application import (
    AnalysisJobDispatcher,
    AnalysisJobNotFoundError,
    GetAnalysisJob,
    StartAnalysis,
)
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import SqlAlchemyAnalysisJobStore
from bugle.modules.repository.application import RepositoryNotFoundError
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore
from bugle.workers.dispatcher import CeleryAnalysisJobDispatcher

logger = logging.getLogger(__name__)

router = APIRouter(tags=["analyses"])


class AnalysisJobResponse(BaseModel):
    job_id: UUID
    repository_id: UUID
    status: AnalysisJobStatus
    stage: AnalysisStage | None
    attempt: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error_code: str | None
    error_message: str | None


def to_analysis_job_response(job: AnalysisJob) -> AnalysisJobResponse:
    return AnalysisJobResponse(
        job_id=job.id,
        repository_id=job.repository_id,
        status=job.status,
        stage=job.stage,
        attempt=job.attempt,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        error_code=job.error_code,
        error_message=job.error_message,
    )


def analysis_job_location(job_id: UUID) -> str:
    return f"/analyses/{job_id}"


def get_analysis_job_dispatcher() -> AnalysisJobDispatcher:
    return CeleryAnalysisJobDispatcher()


@router.post(
    "/repositories/{repository_id}/analyses",
    response_model=AnalysisJobResponse,
    status_code=202,
    responses={
        200: {
            "model": AnalysisJobResponse,
            "description": "The repository already has a queued or running job",
        },
        202: {"description": "A new analysis job was queued"},
        404: {"description": "Repository not found"},
    },
)
def start_analysis(
    repository_id: UUID,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    dispatcher: Annotated[AnalysisJobDispatcher, Depends(get_analysis_job_dispatcher)],
) -> AnalysisJobResponse:
    use_case = StartAnalysis(
        SqlAlchemyRepositoryStore(db), SqlAlchemyAnalysisJobStore(db)
    )
    try:
        result = use_case.start(repository_id)
        db.commit()
    except RepositoryNotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise
    if result.created:
        try:
            dispatcher.dispatch(result.job.id)
        except Exception:
            # Commit and Redis publication are not atomic. Keep the queued job
            # so it can be recovered later; do not mark it failed.
            logger.exception(
                "Failed to dispatch analysis job %s; job remains queued",
                result.job.id,
            )
            raise
        try:
            SqlAlchemyAnalysisJobStore(db).record_dispatch_attempt(
                result.job.id, now=datetime.now(UTC)
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Dispatched analysis job %s but failed to record last_dispatched_at",
                result.job.id,
            )
        response.headers["Location"] = analysis_job_location(result.job.id)
    else:
        response.status_code = 200
    return to_analysis_job_response(result.job)


@router.get(
    "/analyses/{job_id}",
    response_model=AnalysisJobResponse,
    responses={404: {"description": "Analysis job not found"}},
)
def get_analysis_job(
    job_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> AnalysisJobResponse:
    use_case = GetAnalysisJob(SqlAlchemyAnalysisJobStore(db))
    try:
        job = use_case.get(job_id)
    except AnalysisJobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return to_analysis_job_response(job)
