from datetime import timedelta

from bugle.core.settings import Settings, get_settings
from bugle.modules.analysis.application.republish_queued_jobs import (
    RepublishQueuedJobs,
    RepublishResult,
)
from bugle.modules.analysis.infrastructure.queued_job_reservation import (
    SqlAlchemyQueuedJobReservation,
)
from bugle.workers.dispatcher import CeleryAnalysisJobDispatcher


def build_republish_queued_jobs(
    settings: Settings | None = None,
) -> RepublishQueuedJobs:
    """Wire the queued-job republisher with production adapters."""
    settings = settings or get_settings()
    return RepublishQueuedJobs(
        SqlAlchemyQueuedJobReservation(),
        CeleryAnalysisJobDispatcher(),
        batch_size=settings.republish_batch_size,
        grace_period=timedelta(seconds=settings.republish_grace_period_seconds),
        cooldown=timedelta(seconds=settings.republish_dispatch_cooldown_seconds),
    )


def republish_queued_jobs() -> RepublishResult:
    return build_republish_queued_jobs().run()


def main() -> None:
    result = republish_queued_jobs()
    print(
        "reserved="
        f"{len(result.reserved)} published={len(result.published)} "
        f"failed={len(result.failed)}"
    )


if __name__ == "__main__":
    main()
