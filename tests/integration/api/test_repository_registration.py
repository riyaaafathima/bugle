from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from bugle.modules.repository.infrastructure import RepositoryModel

REMOTE_URL = "https://github.com/example/bugle-app.git"
SECRET = "ghp_supersecret"


def _repository_count(db_session: Session) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(RepositoryModel)) or 0


def _stored_remote_urls(db_session: Session) -> list[str]:
    db_session.expire_all()
    return list(db_session.scalars(select(RepositoryModel.remote_url)))


def test_register_repository_returns_201_and_body(
    api_client: TestClient, db_session: Session
) -> None:
    response = api_client.post(
        "/repositories",
        json={"remote_url": REMOTE_URL},
    )

    assert response.status_code == 201
    body = response.json()
    assert UUID(body["id"])
    assert body["name"] == "bugle-app"
    assert body["remote_url"] == REMOTE_URL
    assert body["default_branch"] is None
    assert body["status"] == "pending"
    assert body["created_at"]

    count = db_session.scalar(
        select(func.count())
        .select_from(RepositoryModel)
        .where(RepositoryModel.remote_url == REMOTE_URL)
    )
    assert count == 1


def test_register_repository_accepts_explicit_name(api_client: TestClient) -> None:
    response = api_client.post(
        "/repositories",
        json={"remote_url": REMOTE_URL, "name": "custom-name"},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "custom-name"


def test_register_repository_returns_409_for_duplicate_url(
    api_client: TestClient,
) -> None:
    payload = {"remote_url": REMOTE_URL}
    first = api_client.post("/repositories", json=payload)
    assert first.status_code == 201

    duplicate = api_client.post("/repositories", json=payload)

    assert duplicate.status_code == 409
    assert "already registered" in duplicate.json()["detail"]


def test_register_repository_returns_422_for_missing_remote_url(
    api_client: TestClient,
) -> None:
    response = api_client.post("/repositories", json={})

    assert response.status_code == 422


def test_register_repository_returns_400_for_blank_remote_url(
    api_client: TestClient,
) -> None:
    response = api_client.post(
        "/repositories",
        json={"remote_url": "   "},
    )

    assert response.status_code == 400
    assert "Remote URL" in response.json()["detail"]


def test_register_repository_returns_400_for_url_without_repo_path(
    api_client: TestClient,
) -> None:
    response = api_client.post(
        "/repositories",
        json={"remote_url": "https://github.com/"},
    )

    assert response.status_code == 400
    assert "github.com/<owner>/<repository>" in response.json()["detail"]


def test_register_repository_rolls_back_when_commit_fails(
    api_client_http_errors: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_commit() -> None:
        raise SQLAlchemyError("simulated commit failure")

    monkeypatch.setattr(db_session, "commit", failing_commit)

    response = api_client_http_errors.post(
        "/repositories", json={"remote_url": REMOTE_URL}
    )

    assert response.status_code == 500
    db_session.expire_all()
    count = db_session.scalar(select(func.count()).select_from(RepositoryModel))
    assert count == 0


@pytest.mark.parametrize(
    "remote_url",
    [
        "https://github.com/example/bugle-app",
        "https://github.com/example/bugle-app.git",
        "https://github.com/example/bugle-app/",
        "https://github.com/Example/Bugle-App",
    ],
    ids=["plain", "dot-git", "trailing-slash", "uppercase"],
)
def test_register_repository_stores_canonical_url(
    api_client: TestClient, db_session: Session, remote_url: str
) -> None:
    response = api_client.post("/repositories", json={"remote_url": remote_url})

    assert response.status_code == 201
    body = response.json()
    assert body["remote_url"] == REMOTE_URL
    assert body["name"] == "bugle-app"
    assert _stored_remote_urls(db_session) == [REMOTE_URL]


@pytest.mark.parametrize(
    "variant",
    [
        "https://github.com/example/bugle-app",
        "https://github.com/example/bugle-app/",
        "https://github.com/EXAMPLE/BUGLE-APP.git",
        "  https://github.com/Example/bugle-app.git/  ",
    ],
)
def test_register_repository_returns_409_for_duplicate_url_variant(
    api_client: TestClient, db_session: Session, variant: str
) -> None:
    first = api_client.post("/repositories", json={"remote_url": REMOTE_URL})
    assert first.status_code == 201

    duplicate = api_client.post("/repositories", json={"remote_url": variant})

    assert duplicate.status_code == 409
    assert "already registered" in duplicate.json()["detail"]
    assert _repository_count(db_session) == 1


@pytest.mark.parametrize(
    "remote_url",
    [
        "https://gitlab.com/example/bugle-app.git",
        "http://github.com/example/bugle-app.git",
        "file:///etc/passwd",
        "/tmp/bugle-app.git",
        "git@github.com:example/bugle-app.git",
        "ssh://git@github.com/example/bugle-app.git",
        f"https://user:{SECRET}@github.com/example/bugle-app.git",
        f"https://{SECRET}@github.com/example/bugle-app.git",
        "https://localhost/example/bugle-app.git",
        "not a url",
        "   ",
    ],
    ids=[
        "non-github",
        "http",
        "file-url",
        "local-path",
        "scp-style",
        "ssh",
        "user-password",
        "token-only",
        "localhost",
        "garbage",
        "whitespace",
    ],
)
def test_register_repository_rejects_url_with_400_and_persists_nothing(
    api_client: TestClient, db_session: Session, remote_url: str
) -> None:
    response = api_client.post("/repositories", json={"remote_url": remote_url})

    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
    assert SECRET not in response.text
    assert _repository_count(db_session) == 0


def test_register_repository_never_persists_credentials(
    api_client: TestClient, db_session: Session
) -> None:
    api_client.post(
        "/repositories",
        json={"remote_url": f"https://user:{SECRET}@github.com/example/bugle-app"},
    )
    api_client.post("/repositories", json={"remote_url": REMOTE_URL})

    stored = _stored_remote_urls(db_session)
    assert stored == [REMOTE_URL]
    assert all(SECRET not in url and "@" not in url for url in stored)


def test_register_repository_returns_422_for_empty_remote_url(
    api_client: TestClient, db_session: Session
) -> None:
    response = api_client.post("/repositories", json={"remote_url": ""})

    assert response.status_code == 422
    assert _repository_count(db_session) == 0


def test_register_repository_returns_422_for_name_over_255_chars(
    api_client: TestClient, db_session: Session
) -> None:
    response = api_client.post(
        "/repositories", json={"remote_url": REMOTE_URL, "name": "x" * 256}
    )

    assert response.status_code == 422
    assert _repository_count(db_session) == 0


def test_register_repository_accepts_name_of_255_chars(
    api_client: TestClient,
) -> None:
    response = api_client.post(
        "/repositories", json={"remote_url": REMOTE_URL, "name": "x" * 255}
    )

    assert response.status_code == 201
    assert response.json()["name"] == "x" * 255


def test_register_repository_returns_422_for_url_over_2048_chars(
    api_client: TestClient, db_session: Session
) -> None:
    long_url = "https://github.com/example/" + "a" * 2048

    response = api_client.post("/repositories", json={"remote_url": long_url})

    assert response.status_code == 422
    assert _repository_count(db_session) == 0
