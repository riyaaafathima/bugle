from datetime import timedelta

from bugle.core.settings import Settings, get_settings
from bugle.modules.analysis.application.recover_stale_running_jobs import (
    RecoverStaleRunningJobs,
    RecoverStaleRunningJobsResult,
)
from bugle.modules.analysis.infrastructure.stale_running_job_recovery import (
    SqlAlchemyStaleRunningJobRecovery,
)


def build_recover_stale_running_jobs(
    settings: Settings | None = None,
) -> RecoverStaleRunningJobs:
    """Wire stale-running recovery with production adapters."""
    settings = settings or get_settings()
    return RecoverStaleRunningJobs(
        SqlAlchemyStaleRunningJobRecovery(),
        batch_size=settings.stale_running_recovery_batch_size,
        stale_threshold=timedelta(seconds=settings.stale_running_threshold_seconds),
    )


def recover_stale_running_jobs() -> RecoverStaleRunningJobsResult:
    return build_recover_stale_running_jobs().run()


def main() -> None:
    result = recover_stale_running_jobs()
    print(f"recovered={len(result.recovered)}")


if __name__ == "__main__":
    main()
