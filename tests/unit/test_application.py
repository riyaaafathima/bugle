from fastapi import FastAPI
from fastapi.testclient import TestClient

from bugle.core.settings import get_settings
from bugle.main import create_app


def test_create_app_returns_fastapi_instance() -> None:
    app = create_app()

    assert isinstance(app, FastAPI)
    assert app.title == get_settings().app_name


def test_create_app_exposes_health_route(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
