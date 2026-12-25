import pytest
from redis import Redis
from redis.exceptions import RedisError

from bugle.core.settings import get_settings
from bugle.workers.celery_app import check_broker_connection, create_celery_app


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
