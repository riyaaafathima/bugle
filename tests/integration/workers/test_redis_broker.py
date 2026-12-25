import pytest
from redis import Redis
from redis.exceptions import RedisError

from bugle.core.settings import get_settings
from bugle.workers.celery_app import (
    REDIS_VISIBILITY_TIMEOUT_SECONDS,
    check_broker_connection,
    create_celery_app,
)


@pytest.fixture(scope="session")
def redis_broker_url() -> str:
    broker_url = get_settings().celery_broker_url
    client = Redis.from_url(broker_url, socket_connect_timeout=1)
    try:
        client.ping()
    except RedisError:
        pytest.skip("Redis is not reachable")
    finally:
        client.close()
    return broker_url


def test_celery_app_can_connect_to_redis(redis_broker_url: str) -> None:
    celery_app = create_celery_app()

    check_broker_connection(celery_app)

    assert celery_app.conf.broker_url == redis_broker_url


def test_redis_channel_uses_configured_visibility_timeout(
    redis_broker_url: str,
) -> None:
    """Confirm the live Redis transport applies the configured timeout.

    This checks broker configuration only. It does not crash a worker or
    prove that an unacked message is redelivered after a process loss.
    """
    celery_app = create_celery_app()

    with celery_app.connection_for_write() as connection:
        connection.ensure_connection(max_retries=0)
        channel = connection.default_channel
        assert celery_app.conf.broker_url == redis_broker_url
        assert channel.visibility_timeout == REDIS_VISIBILITY_TIMEOUT_SECONDS
