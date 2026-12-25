from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from bugle.api.analyses import get_analysis_job_dispatcher
from bugle.infrastructure.database import get_db
from bugle.main import create_app
from bugle.modules.repository.infrastructure import RepositoryModel


class RecordingDispatcher:
    """Records dispatched job IDs without talking to Redis."""

    def __init__(self) -> None:
        self.calls: list[UUID] = []
        self.error: Exception | None = None

    def dispatch(self, job_id: UUID) -> None:
        self.calls.append(job_id)
        if self.error is not None:
            raise self.error


@pytest.fixture
def analysis_dispatcher() -> RecordingDispatcher:
    return RecordingDispatcher()


def _api_client(
    db_session: Session,
    dispatcher: RecordingDispatcher,
    *,
    raise_server_exceptions: bool,
) -> Iterator[TestClient]:
    app = create_app()

    def override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_analysis_job_dispatcher] = lambda: dispatcher
    db_session.execute(delete(RepositoryModel))
    db_session.flush()
    # Commit the cleanup savepoint so a later session.rollback() in the
    # request handler cannot restore rows from previous tests.
    db_session.commit()
    with TestClient(app, raise_server_exceptions=raise_server_exceptions) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def api_client(
    db_session: Session, analysis_dispatcher: RecordingDispatcher
) -> Iterator[TestClient]:
    yield from _api_client(
        db_session, analysis_dispatcher, raise_server_exceptions=True
    )


@pytest.fixture
def api_client_http_errors(
    db_session: Session, analysis_dispatcher: RecordingDispatcher
) -> Iterator[TestClient]:
    """Same as api_client, but return HTTP 500 instead of re-raising."""
    yield from _api_client(
        db_session, analysis_dispatcher, raise_server_exceptions=False
    )
