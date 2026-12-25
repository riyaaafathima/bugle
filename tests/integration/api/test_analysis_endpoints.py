from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from bugle.modules.analysis.domain import AnalysisJob, AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import (
    AnalysisJobModel,
    SqlAlchemyAnalysisJobStore,
)

REMOTE_URL = "https://github.com/example/bugle-app.git"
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


@pytest.fixture(autouse=True)
def require_analysis_jobs_table(database_engine: Engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("analysis_jobs"):
        pytest.skip("analysis_jobs table missing; run `alembic upgrade head`")
    columns = {column["name"] for column in inspector.get_columns("analysis_jobs")}
    if "last_dispatched_at" not in columns:
        pytest.skip(
            "analysis_jobs.last_dispatched_at missing; run `alembic upgrade head`"
        )


@pytest.fixture
def repository_id(api_client: TestClient) -> UUID:
    response = api_client.post("/repositories", json={"remote_url": REMOTE_URL})
    assert response.status_code == 201
    return UUID(response.json()["id"])


def _job_count(session: Session, repository_id: UUID) -> int:
    return session.scalar(
        select(func.count())
        .select_from(AnalysisJobModel)
        .where(AnalysisJobModel.repository_id == repository_id)
    )


def _store_committed(session: Session, job: AnalysisJob) -> None:
    SqlAlchemyAnalysisJobStore(session).save(job)
    session.commit()


class TestStartAnalysis:
    def test_queues_new_job_with_202_and_location(
        self,
        api_client: TestClient,
        db_session: Session,
        repository_id: UUID,
        analysis_dispatcher,
    ) -> None:
        response = api_client.post(f"/repositories/{repository_id}/analyses")

        assert response.status_code == 202
        body = response.json()
        assert set(body) == RESPONSE_FIELDS
        assert body["repository_id"] == str(repository_id)
        assert body["status"] == "queued"
        assert body["stage"] is None
        assert body["attempt"] == 0
        assert datetime.fromisoformat(body["created_at"]).tzinfo is not None
        for field in ("started_at", "finished_at", "error_code", "error_message"):
            assert body[field] is None
        assert response.headers["location"] == f"/analyses/{body['job_id']}"
        assert _job_count(db_session, repository_id) == 1
        assert analysis_dispatcher.calls == [UUID(body["job_id"])]
        db_session.expire_all()
        stored = db_session.get(AnalysisJobModel, UUID(body["job_id"]))
        assert stored is not None
        assert stored.last_dispatched_at is not None
        assert stored.status is AnalysisJobStatus.QUEUED

    def test_returns_existing_active_job_with_200(
        self,
        api_client: TestClient,
        db_session: Session,
        repository_id: UUID,
        analysis_dispatcher,
    ) -> None:
        first = api_client.post(f"/repositories/{repository_id}/analyses")

        second = api_client.post(f"/repositories/{repository_id}/analyses")

        assert first.status_code == 202
        assert second.status_code == 200
        assert second.json() == first.json()
        assert "location" not in second.headers
        assert _job_count(db_session, repository_id) == 1
        assert analysis_dispatcher.calls == [UUID(first.json()["job_id"])]

    def test_returns_running_job_instead_of_queueing_another(
        self, api_client: TestClient, db_session: Session, repository_id: UUID
    ) -> None:
        running = (
            AnalysisJob(repository_id=repository_id)
            .start()
            .enter_stage(AnalysisStage.PARSING)
        )
        _store_committed(db_session, running)

        response = api_client.post(f"/repositories/{repository_id}/analyses")

        assert response.status_code == 200
        body = response.json()
        assert body["job_id"] == str(running.id)
        assert body["status"] == "running"
        assert body["stage"] == "parsing"
        assert body["attempt"] == 1
        assert _job_count(db_session, repository_id) == 1

    def test_queues_new_job_once_previous_job_finished(
        self, api_client: TestClient, db_session: Session, repository_id: UUID
    ) -> None:
        finished = AnalysisJob(repository_id=repository_id).start().succeed()
        _store_committed(db_session, finished)

        response = api_client.post(f"/repositories/{repository_id}/analyses")

        assert response.status_code == 202
        assert response.json()["job_id"] != str(finished.id)
        assert _job_count(db_session, repository_id) == 2

    def test_returns_404_for_missing_repository(
        self, api_client: TestClient, db_session: Session
    ) -> None:
        missing_id = uuid4()

        response = api_client.post(f"/repositories/{missing_id}/analyses")

        assert response.status_code == 404
        assert response.json() == {"detail": f"Repository {missing_id} was not found."}
        assert _job_count(db_session, missing_id) == 0

    def test_returns_422_for_invalid_uuid(self, api_client: TestClient) -> None:
        response = api_client.post("/repositories/not-a-uuid/analyses")

        assert response.status_code == 422

    def test_dispatch_failure_leaves_the_queued_job_unfailed(
        self,
        api_client_http_errors: TestClient,
        db_session: Session,
        analysis_dispatcher,
    ) -> None:
        created = api_client_http_errors.post(
            "/repositories", json={"remote_url": REMOTE_URL}
        )
        repository_id = UUID(created.json()["id"])
        analysis_dispatcher.error = ConnectionError("redis unavailable")

        response = api_client_http_errors.post(
            f"/repositories/{repository_id}/analyses"
        )

        assert response.status_code == 500
        db_session.expire_all()
        job = db_session.scalars(
            select(AnalysisJobModel).where(
                AnalysisJobModel.repository_id == repository_id
            )
        ).one()
        assert job.status is AnalysisJobStatus.QUEUED
        assert job.error_code is None
        assert job.error_message is None
        assert job.last_dispatched_at is None
        assert analysis_dispatcher.calls == [job.id]


class TestGetAnalysisJob:
    def test_returns_job_created_by_start(
        self, api_client: TestClient, repository_id: UUID
    ) -> None:
        created = api_client.post(f"/repositories/{repository_id}/analyses")

        response = api_client.get(created.headers["location"])

        assert response.status_code == 200
        assert response.json() == created.json()

    def test_returns_persisted_failure_details(
        self, api_client: TestClient, db_session: Session, repository_id: UUID
    ) -> None:
        created_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        failed = (
            AnalysisJob(repository_id=repository_id, created_at=created_at)
            .start(now=created_at + timedelta(seconds=1))
            .fail(
                error_code="clone_failed",
                error_message="Failed to clone the repository.",
                now=created_at + timedelta(seconds=9),
            )
        )
        _store_committed(db_session, failed)

        response = api_client.get(f"/analyses/{failed.id}")

        assert response.status_code == 200
        body = response.json()
        assert body["job_id"] == str(failed.id)
        assert body["status"] == "failed"
        assert body["stage"] == "cloning"
        assert body["attempt"] == 1
        assert body["error_code"] == "clone_failed"
        assert body["error_message"] == "Failed to clone the repository."
        assert datetime.fromisoformat(body["created_at"]) == created_at
        assert datetime.fromisoformat(body["started_at"]) == failed.started_at
        assert datetime.fromisoformat(body["finished_at"]) == failed.finished_at

    def test_returns_404_for_missing_job(self, api_client: TestClient) -> None:
        missing_id = uuid4()

        response = api_client.get(f"/analyses/{missing_id}")

        assert response.status_code == 404
        assert response.json() == {
            "detail": f"Analysis job {missing_id} was not found."
        }

    def test_returns_422_for_invalid_uuid(self, api_client: TestClient) -> None:
        response = api_client.get("/analyses/not-a-uuid")

        assert response.status_code == 422
