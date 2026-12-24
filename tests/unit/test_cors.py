from fastapi.testclient import TestClient

from bugle.core.settings import get_settings


def test_health_allows_configured_frontend_origin(client: TestClient) -> None:
    origin = get_settings().frontend_origin
    response = client.get("/health", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
