import logging
from uuid import UUID

from bugle.modules.analysis.domain import AnalysisJob
from bugle.modules.analysis.infrastructure import build_run_analysis_job
from bugle.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

EXECUTE_ANALYSIS_TASK = "bugle.workers.analysis_tasks.execute_analysis"


@celery_app.task(name=EXECUTE_ANALYSIS_TASK)
def execute_analysis(job_id: str) -> dict[str, str | None]:
    """Run one analysis job through the existing application use case.

    ``None`` from ``RunAnalysisJob.run`` means the job was not claimable. That
    is a skipped execution, not an analysis failure. Pipeline failures are
    recorded by the use case and returned as a completed task outcome.
    Unexpected exceptions, including a failure to record job failure, propagate.
    """
    parsed_id = UUID(job_id)
    result = build_run_analysis_job().run(parsed_id)
    if result is None:
        logger.info(
            "Analysis job %s was not claimable; skipping Celery execution",
            parsed_id,
        )
        return _outcome(parsed_id, outcome="skipped", job=None)
    return _outcome(parsed_id, outcome="completed", job=result)


def _outcome(
    job_id: UUID, *, outcome: str, job: AnalysisJob | None
) -> dict[str, str | None]:
    return {
        "job_id": str(job_id),
        "outcome": outcome,
        "status": None if job is None else job.status.value,
    }
