from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure.models import AnalysisJobModel


def to_model(job: AnalysisJob) -> AnalysisJobModel:
    return AnalysisJobModel(
        id=job.id,
        repository_id=job.repository_id,
        status=job.status,
        stage=job.stage,
        attempt=job.attempt,
        commit_sha=job.commit_sha,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        heartbeat_at=job.heartbeat_at,
        last_dispatched_at=job.last_dispatched_at,
    )


def to_entity(model: AnalysisJobModel) -> AnalysisJob:
    return AnalysisJob(
        id=model.id,
        repository_id=model.repository_id,
        status=model.status,
        stage=model.stage,
        attempt=model.attempt,
        commit_sha=model.commit_sha,
        error_code=model.error_code,
        error_message=model.error_message,
        created_at=model.created_at,
        started_at=model.started_at,
        finished_at=model.finished_at,
        heartbeat_at=model.heartbeat_at,
        last_dispatched_at=model.last_dispatched_at,
    )
