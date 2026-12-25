from celery import Celery
from kombu import Queue

from bugle.core.settings import Settings, get_settings

ANALYSIS_QUEUE = "analysis"
"""Queue used for repository analysis jobs."""


def create_celery_app(settings: Settings | None = None) -> Celery:
    """Build the Celery application used as Bugle's Redis broker client.

    Instantiating the app does not open a broker connection. No result backend
    is configured: PostgreSQL remains the source of truth for job state.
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
        task_default_queue=ANALYSIS_QUEUE,
        task_queues=(Queue(ANALYSIS_QUEUE),),
        task_ignore_result=True,
        result_backend=None,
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
