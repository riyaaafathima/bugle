from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_engine, get_session_factory


@pytest.fixture(scope="session")
def database_engine() -> Engine:
    engine = get_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("PostgreSQL is not reachable")
    if not inspect(engine).has_table("repositories"):
        pytest.skip("Database is not migrated; run `alembic upgrade head`")
    return engine


@pytest.fixture
def db_session(database_engine: Engine) -> Iterator[Session]:
    """Session inside an outer transaction that is rolled back after each test."""
    connection = database_engine.connect()
    transaction = connection.begin()
    session = get_session_factory()(
        bind=connection, join_transaction_mode="create_savepoint"
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
