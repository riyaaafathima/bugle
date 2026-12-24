import pytest
from fastapi.testclient import TestClient

INVALID_IDS = ["not-a-uuid", "123", "zzzz-zzzz"]


@pytest.mark.parametrize("repository_id", INVALID_IDS)
def test_start_analysis_returns_422_for_invalid_uuid_without_database(
    client: TestClient, repository_id: str
) -> None:
    response = client.post(f"/repositories/{repository_id}/analyses")

    assert response.status_code == 422


@pytest.mark.parametrize("job_id", INVALID_IDS)
def test_get_analysis_job_returns_422_for_invalid_uuid_without_database(
    client: TestClient, job_id: str
) -> None:
    response = client.get(f"/analyses/{job_id}")

    assert response.status_code == 422
