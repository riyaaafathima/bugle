import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("repository_id", ["not-a-uuid", "123", "zzzz-zzzz"])
def test_get_repository_returns_422_for_invalid_uuid_without_database(
    client: TestClient, repository_id: str
) -> None:
    response = client.get(f"/repositories/{repository_id}")

    assert response.status_code == 422
