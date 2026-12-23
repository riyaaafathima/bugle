from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_session_factory
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import (
    RepositoryModel,
    SqlAlchemyRepositoryStore,
)


@pytest.fixture
def store(db_session: Session) -> SqlAlchemyRepositoryStore:
    db_session.execute(delete(RepositoryModel))
    return SqlAlchemyRepositoryStore(db_session)


def make_repository(**overrides: object) -> Repository:
    fields: dict[str, object] = {
        "name": "project",
        "remote_url": f"https://github.com/example/{uuid4().hex}.git",
    }
    fields.update(overrides)
    return Repository(**fields)


def count_rows(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(RepositoryModel))


def test_save_then_get_by_id_returns_equal_entity(
    store: SqlAlchemyRepositoryStore, db_session: Session
) -> None:
    repository = make_repository(default_branch="main")

    store.save(repository)
    db_session.expunge_all()
    found = store.get_by_id(repository.id)

    assert found == repository
    assert isinstance(found, Repository)


def test_get_by_id_returns_none_when_missing(
    store: SqlAlchemyRepositoryStore,
) -> None:
    assert store.get_by_id(uuid4()) is None


def test_save_existing_repository_updates_it(
    store: SqlAlchemyRepositoryStore, db_session: Session
) -> None:
    repository = make_repository()
    store.save(repository)

    repository.status = RepositoryStatus.READY
    repository.default_branch = "develop"
    store.save(repository)
    db_session.expunge_all()

    found = store.get_by_id(repository.id)
    assert found is not None
    assert found.status is RepositoryStatus.READY
    assert found.default_branch == "develop"
    assert count_rows(db_session) == 1


def test_get_by_remote_url_finds_matching_repository(
    store: SqlAlchemyRepositoryStore,
) -> None:
    repository = make_repository()
    store.save(make_repository())
    store.save(repository)

    assert store.get_by_remote_url(repository.remote_url) == repository


def test_get_by_remote_url_returns_none_when_missing(
    store: SqlAlchemyRepositoryStore,
) -> None:
    assert store.get_by_remote_url("https://example.com/missing.git") is None


def test_list_all_returns_newest_first(store: SqlAlchemyRepositoryStore) -> None:
    now = datetime.now(UTC)
    oldest = make_repository(created_at=now - timedelta(minutes=2))
    newest = make_repository(created_at=now)
    middle = make_repository(created_at=now - timedelta(minutes=1))
    for repository in (oldest, newest, middle):
        store.save(repository)

    assert store.list_all() == [newest, middle, oldest]


def test_list_all_returns_empty_list_when_no_repositories(
    store: SqlAlchemyRepositoryStore,
) -> None:
    assert store.list_all() == []


def test_delete_removes_repository(
    store: SqlAlchemyRepositoryStore, db_session: Session
) -> None:
    repository = make_repository()
    store.save(repository)

    assert store.delete(repository.id) is True
    assert store.get_by_id(repository.id) is None
    assert count_rows(db_session) == 0


def test_delete_returns_false_when_missing(store: SqlAlchemyRepositoryStore) -> None:
    assert store.delete(uuid4()) is False


def test_store_does_not_commit(store: SqlAlchemyRepositoryStore) -> None:
    repository = make_repository()

    store.save(repository)

    with get_session_factory()() as other_session:
        assert other_session.get(RepositoryModel, repository.id) is None
