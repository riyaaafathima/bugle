from uuid import UUID

from bugle.workers.analysis_tasks import execute_analysis


class CeleryAnalysisJobDispatcher:
    """Sends analysis jobs to the registered Celery task.

    The task payload is only the job ID as a string. Publication uses the
    existing broker configuration and does not wait for a result.
    """

    def dispatch(self, job_id: UUID) -> None:
        execute_analysis.delay(str(job_id))
