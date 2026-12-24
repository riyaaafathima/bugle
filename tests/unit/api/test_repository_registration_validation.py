import pytest
from fastapi.testclient import TestClient

REMOTE_URL = "https://github.com/example/bugle-app.git"


def test_register_repository_returns_422_without_database(
    client: TestClient,
) -> None:
    """Request schema validation runs before the database dependency is used."""

    response = client.post("/repositories", json={})

    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"remote_url": ""},
        {"remote_url": "https://github.com/example/" + "a" * 2048},
        {"remote_url": REMOTE_URL, "name": "x" * 256},
    ],
    ids=["empty-url", "url-too-long", "name-too-long"],
)
def test_register_repository_rejects_length_violations_before_database(
    client: TestClient, payload: dict[str, str]
) -> None:
    response = client.post("/repositories", json=payload)

    assert response.status_code == 422
