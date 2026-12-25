from celery import Celery
from kombu import Queue

from bugle.core.settings import Settings, get_settings

ANALYSIS_QUEUE = "analysis"
"""Queue used for repository analysis jobs."""

REDIS_VISIBILITY_TIMEOUT_SECONDS = 3600
"""Seconds Redis waits before restoring an unacked analysis message.

Git clone and ``rev-parse`` are each capped by ``clone_timeout_seconds``
(default 120s). Discovery, parsing, extraction and graph build have no
wall-clock limit, but they run against a workspace capped at 500 MiB and
100_000 files. One hour sits well above the Git budget and leaves a wide
margin for those later stages. If a legitimate run ever exceeds this value,
Redis may redeliver the message; PostgreSQL claiming still prevents a second
execution of a job that is no longer queued.
"""


def create_celery_app(settings: Settings | None = None) -> Celery:
    """Build the Celery application used as Bugle's Redis broker client.

    Instantiating the app does not open a broker connection. No result backend
    is configured: PostgreSQL remains the source of truth for job state.

    Late acknowledgements keep a message unacked until the task finishes, so a
    lost worker can have that message restored. Prefetch is limited to one
    message per process to reduce the number of reserved jobs. Ordinary task
    exceptions are still acknowledged: analysis failures are recorded in
    PostgreSQL, and this task does not retry itself.
    """
    settings = settings or get_settings()
    celery_app = Celery("bugle")
    celery_app.conf.update(
        broker_url=settings.celery_broker_url,
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        broker_connection_retry=True,
        broker_connection_retry_on_startup=True,
        broker_connection_max_retries=10,
        broker_connection_timeout=4.0,
        broker_transport_options={
            "visibility_timeout": REDIS_VISIBILITY_TIMEOUT_SECONDS,
        },
        task_default_queue=ANALYSIS_QUEUE,
        task_queues=(Queue(ANALYSIS_QUEUE),),
        task_ignore_result=True,
        result_backend=None,
        task_acks_late=True,
        task_acks_on_failure_or_timeout=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        imports=("bugle.workers.analysis_tasks",),
    )
    return celery_app


def check_broker_connection(celery_app: Celery) -> None:
    """Open a broker connection and confirm Redis accepts it.

    Raises the underlying transport error if Redis cannot be reached.
    """
    with celery_app.connection_for_write() as connection:
        connection.ensure_connection(max_retries=0)


celery_app = create_celery_app()
# Celery CLI looks for ``app`` by default: ``celery -A bugle.workers.celery_app``.
app = celery_app
