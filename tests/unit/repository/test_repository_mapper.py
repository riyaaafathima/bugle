from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import RepositoryModel
from bugle.modules.repository.infrastructure.mappers import to_entity, to_model


def make_repository() -> Repository:
    return Repository(
        id=uuid4(),
        name="project",
        remote_url="https://github.com/example/project.git",
        default_branch="main",
        status=RepositoryStatus.READY,
        created_at=datetime(2026, 1, 15, 10, 30, tzinfo=UTC),
    )


def test_to_model_copies_every_field() -> None:
    repository = make_repository()

    model = to_model(repository)

    assert isinstance(model, RepositoryModel)
    assert model.id == repository.id
    assert model.name == repository.name
    assert model.remote_url == repository.remote_url
    assert model.default_branch == repository.default_branch
    assert model.status is repository.status
    assert model.created_at == repository.created_at


def test_to_entity_copies_every_field() -> None:
    model = to_model(make_repository())

    repository = to_entity(model)

    assert isinstance(repository, Repository)
    assert repository.id == model.id
    assert repository.name == model.name
    assert repository.remote_url == model.remote_url
    assert repository.default_branch == model.default_branch
    assert repository.status is model.status
    assert repository.created_at == model.created_at


def test_to_entity_normalizes_created_at_to_utc() -> None:
    model = to_model(make_repository())
    model.created_at = datetime(
        2026, 1, 15, 16, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    repository = to_entity(model)

    assert repository.created_at == datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
    assert repository.created_at.tzinfo is UTC


def test_round_trip_preserves_entity() -> None:
    repository = make_repository()

    assert to_entity(to_model(repository)) == repository


def test_maps_missing_default_branch() -> None:
    repository = Repository(name="project", remote_url="https://example.com/p.git")

    assert to_model(repository).default_branch is None
    assert to_entity(to_model(repository)).default_branch is None
