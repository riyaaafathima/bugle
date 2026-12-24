from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from bugle.modules.repository.domain import RepositoryStatus
from bugle.modules.repository.infrastructure import RepositoryModel

REMOTE_URL = "https://github.com/example/bugle-app.git"


def test_get_repository_returns_200_matching_registration_response(
    api_client: TestClient,
) -> None:
    created = api_client.post("/repositories", json={"remote_url": REMOTE_URL})
    assert created.status_code == 201

    response = api_client.get(f"/repositories/{created.json()['id']}")

    assert response.status_code == 200
    assert response.json() == created.json()


def test_get_repository_reflects_persisted_database_values(
    api_client: TestClient, db_session: Session
) -> None:
    repository_id = uuid4()
    created_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    db_session.add(
        RepositoryModel(
            id=repository_id,
            name="payments-api",
            remote_url="https://github.com/acme/payments-api.git",
            default_branch="main",
            status=RepositoryStatus.READY,
            created_at=created_at,
        )
    )
    db_session.commit()

    response = api_client.get(f"/repositories/{repository_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(repository_id)
    assert body["name"] == "payments-api"
    assert body["remote_url"] == "https://github.com/acme/payments-api.git"
    assert body["default_branch"] == "main"
    assert body["status"] == "ready"
    assert datetime.fromisoformat(body["created_at"]) == created_at


def test_get_repository_returns_404_for_unknown_id(api_client: TestClient) -> None:
    missing_id = uuid4()

    response = api_client.get(f"/repositories/{missing_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": f"Repository {missing_id} was not found."}


def test_get_repository_returns_422_for_invalid_uuid(api_client: TestClient) -> None:
    response = api_client.get("/repositories/not-a-uuid")

    assert response.status_code == 422
