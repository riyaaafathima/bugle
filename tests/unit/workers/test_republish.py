from datetime import timedelta

from bugle.core.settings import Settings
from bugle.workers.republish import build_republish_queued_jobs


def test_build_republish_queued_jobs_uses_settings() -> None:
    settings = Settings(
        republish_batch_size=3,
        republish_grace_period_seconds=15,
        republish_dispatch_cooldown_seconds=45,
    )

    republisher = build_republish_queued_jobs(settings)

    assert republisher._batch_size == 3
    assert republisher._grace_period == timedelta(seconds=15)
    assert republisher._cooldown == timedelta(seconds=45)
