import importlib
from typing import Any, Self

import pytest
from celery import Celery

from bugle.core.settings import Settings, get_settings
from bugle.workers.celery_app import (
    ANALYSIS_QUEUE,
    REDIS_VISIBILITY_TIMEOUT_SECONDS,
    check_broker_connection,
    create_celery_app,
)


def test_create_celery_app_returns_configured_application() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert isinstance(celery_app, Celery)
    assert celery_app.main == "bugle"


def test_broker_url_comes_from_application_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://redis.example:6379/4")
    get_settings.cache_clear()

    celery_app = create_celery_app()

    assert celery_app.conf.broker_url == "redis://redis.example:6379/4"
    assert get_settings().celery_broker_url == "redis://redis.example:6379/4"


def test_explicit_settings_override_broker_url() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/2")
    )

    assert celery_app.conf.broker_url == "redis://localhost:6379/2"


def test_json_serialization_is_configured() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"


def test_accepted_content_is_restricted_to_json() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert list(celery_app.conf.accept_content) == ["json"]


def test_analysis_queue_is_the_default_queue() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert ANALYSIS_QUEUE == "analysis"
    assert celery_app.conf.task_default_queue == ANALYSIS_QUEUE
    queue_names = [queue.name for queue in celery_app.conf.task_queues]
    assert queue_names == [ANALYSIS_QUEUE]


def test_timezone_and_broker_retry_configuration() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.enable_utc is True
    assert celery_app.conf.broker_connection_retry is True
    assert celery_app.conf.broker_connection_retry_on_startup is True
    assert celery_app.conf.broker_connection_max_retries == 10
    assert celery_app.conf.result_backend is None
    assert celery_app.conf.task_ignore_result is True


def test_late_acknowledgement_and_worker_loss_rejection_are_enabled() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.task_acks_on_failure_or_timeout is True


def test_worker_prefetch_multiplier_is_one() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_redis_visibility_timeout_is_explicitly_configured() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert REDIS_VISIBILITY_TIMEOUT_SECONDS == 3600
    assert celery_app.conf.broker_transport_options == {
        "visibility_timeout": REDIS_VISIBILITY_TIMEOUT_SECONDS,
    }


def test_result_backend_remains_disabled() -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.result_backend is None
    assert celery_app.conf.task_ignore_result is True


def test_creating_celery_app_does_not_connect_to_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_connect(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Celery app creation must not open a Redis connection")

    monkeypatch.setattr("kombu.connection.Connection.connect", fail_connect)
    monkeypatch.setattr("kombu.connection.Connection.ensure_connection", fail_connect)

    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    assert celery_app.conf.broker_url == "redis://localhost:6379/0"


def test_importing_celery_app_module_does_not_connect_to_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_connect(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Importing celery_app must not open a Redis connection")

    monkeypatch.setattr("kombu.connection.Connection.connect", fail_connect)
    monkeypatch.setattr("kombu.connection.Connection.ensure_connection", fail_connect)

    module = importlib.import_module("bugle.workers.celery_app")
    reloaded = importlib.reload(module)

    assert reloaded.celery_app.conf.broker_url == get_settings().celery_broker_url


def test_check_broker_connection_ensures_a_live_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )
    observed: dict[str, Any] = {}

    class FakeConnection:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            observed["closed"] = True

        def ensure_connection(self, max_retries: int) -> None:
            observed["max_retries"] = max_retries

    monkeypatch.setattr(celery_app, "connection_for_write", lambda: FakeConnection())

    check_broker_connection(celery_app)

    assert observed["max_retries"] == 0
    assert observed["closed"] is True


def test_check_broker_connection_propagates_transport_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    celery_app = create_celery_app(
        Settings(celery_broker_url="redis://localhost:6379/0")
    )

    class FailingConnection:
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def ensure_connection(self, max_retries: int) -> None:
            raise ConnectionError("redis unavailable")

    monkeypatch.setattr(celery_app, "connection_for_write", lambda: FailingConnection())

    with pytest.raises(ConnectionError, match="redis unavailable"):
        check_broker_connection(celery_app)
