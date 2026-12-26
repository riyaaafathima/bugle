from datetime import timedelta

from bugle.core.settings import Settings
from bugle.workers.recover import build_recover_stale_running_jobs


def test_build_recover_stale_running_jobs_uses_settings() -> None:
    settings = Settings(
        stale_running_recovery_batch_size=3,
        stale_running_threshold_seconds=90,
    )

    recovery = build_recover_stale_running_jobs(settings)

    assert recovery._batch_size == 3
    assert recovery._stale_threshold == timedelta(seconds=90)
