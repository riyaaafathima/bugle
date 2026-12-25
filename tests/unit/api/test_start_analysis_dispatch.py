import logging
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from bugle.api.analyses import get_analysis_job_dispatcher
from bugle.infrastructure.database import get_db
from bugle.main import create_app
from bugle.modules.analysis.application import StartAnalysisResult
from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus
from bugle.modules.repository.application import RepositoryNotFoundError

RESPONSE_FIELDS = {
    "job_id",
    "repository_id",
    "status",
    "stage",
    "attempt",
    "created_at",
    "started_at",
    "finished_at",
    "error_code",
    "error_message",
}


class FakeSession:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.committed = False

    def commit(self) -> None:
        self.events.append("commit")
        self.committed = True

    def rollback(self) -> None:
        self.events.append("rollback")

    def execute(self, *_args: object, **_kwargs: object) -> None:
        self.events.append("stamp")


class FakeDispatcher:
    def __init__(self, session: FakeSession) -> None:
        self._session = session
        self.calls: list[UUID] = []
        self.committed_before_dispatch: list[bool] = []
        self.error: Exception | None = None

    def dispatch(self, job_id: UUID) -> None:
        self.calls.append(job_id)
        self.committed_before_dispatch.append(self._session.committed)
        self._session.events.append("dispatch")
        if self.error is not None:
            raise self.error


class FakeStartAnalysis:
    def __init__(self, result: StartAnalysisResult | Exception) -> None:
        self._result = result

    def __call__(self, *_args: object, **_kwargs: object) -> "FakeStartAnalysis":
        return self

    def start(self, repository_id: UUID) -> StartAnalysisResult:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


@pytest.fixture
def session() -> FakeSession:
    return FakeSession()


@pytest.fixture
def dispatcher(session: FakeSession) -> FakeDispatcher:
    return FakeDispatcher(session)


@pytest.fixture
def queued_job() -> AnalysisJob:
    return AnalysisJob(repository_id=uuid4())


def _client(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    start_analysis: FakeStartAnalysis,
    monkeypatch: pytest.MonkeyPatch,
    *,
    raise_server_exceptions: bool = True,
) -> TestClient:
    app = create_app()

    def override_get_db() -> Iterator[FakeSession]:
        yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_analysis_job_dispatcher] = lambda: dispatcher
    monkeypatch.setattr("bugle.api.analyses.StartAnalysis", start_analysis)
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def test_newly_created_job_triggers_dispatch(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    queued_job: AnalysisJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=queued_job, created=True)),
        monkeypatch,
    )

    response = client.post(f"/repositories/{queued_job.repository_id}/analyses")

    assert response.status_code == 202
    assert dispatcher.calls == [queued_job.id]
    assert response.headers["location"] == f"/analyses/{queued_job.id}"
    assert set(response.json()) == RESPONSE_FIELDS
    assert response.json()["job_id"] == str(queued_job.id)
    assert response.json()["status"] == "queued"


def test_dispatch_receives_the_job_id(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    queued_job: AnalysisJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=queued_job, created=True)),
        monkeypatch,
    )

    client.post(f"/repositories/{queued_job.repository_id}/analyses")

    assert dispatcher.calls == [queued_job.id]


@pytest.mark.parametrize("running", [False, True], ids=["queued", "running"])
def test_existing_active_job_does_not_trigger_dispatch(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    running: bool,
) -> None:
    job = AnalysisJob(repository_id=uuid4())
    if running:
        job = job.start()
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=job, created=False)),
        monkeypatch,
    )

    response = client.post(f"/repositories/{job.repository_id}/analyses")

    assert response.status_code == 200
    assert dispatcher.calls == []
    assert "location" not in response.headers
    assert response.json()["job_id"] == str(job.id)
    assert response.json()["status"] == job.status.value


def test_database_commit_happens_before_dispatch(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    queued_job: AnalysisJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=queued_job, created=True)),
        monkeypatch,
    )

    response = client.post(f"/repositories/{queued_job.repository_id}/analyses")

    assert response.status_code == 202
    assert session.events == ["commit", "dispatch", "stamp", "commit"]
    assert dispatcher.committed_before_dispatch == [True]


def test_commit_failure_does_not_dispatch(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    queued_job: AnalysisJob,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_commit() -> None:
        session.events.append("commit")
        raise RuntimeError("commit failed")

    session.commit = fail_commit  # type: ignore[method-assign]
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=queued_job, created=True)),
        monkeypatch,
        raise_server_exceptions=False,
    )

    response = client.post(f"/repositories/{queued_job.repository_id}/analyses")

    assert response.status_code == 500
    assert dispatcher.calls == []
    assert "dispatch" not in session.events


def test_broker_dispatch_failure_does_not_mark_the_job_failed(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    queued_job: AnalysisJob,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dispatcher.error = ConnectionError("redis unavailable")
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(StartAnalysisResult(job=queued_job, created=True)),
        monkeypatch,
        raise_server_exceptions=False,
    )

    with caplog.at_level(logging.ERROR):
        response = client.post(f"/repositories/{queued_job.repository_id}/analyses")

    assert response.status_code == 500
    assert session.committed is True
    assert session.events == ["commit", "dispatch"]
    assert queued_job.status is AnalysisJobStatus.QUEUED
    assert queued_job.error_code is None
    assert queued_job.error_message is None
    assert any(
        "Failed to dispatch analysis job" in record.getMessage()
        and record.exc_info is not None
        for record in caplog.records
    )


def test_missing_repository_does_not_dispatch(
    session: FakeSession,
    dispatcher: FakeDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_id = uuid4()
    client = _client(
        session,
        dispatcher,
        FakeStartAnalysis(RepositoryNotFoundError(missing_id)),
        monkeypatch,
    )

    response = client.post(f"/repositories/{missing_id}/analyses")

    assert response.status_code == 404
    assert dispatcher.calls == []
    assert session.events == ["rollback"]
