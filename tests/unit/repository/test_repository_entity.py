from datetime import UTC, datetime, timedelta
from uuid import UUID

from bugle.modules.repository.domain import Repository, RepositoryStatus

REMOTE_URL = "https://github.com/example/project.git"


def make_repository(**overrides: object) -> Repository:
    return Repository(name="project", remote_url=REMOTE_URL, **overrides)


def test_creates_repository_with_given_fields() -> None:
    repository = make_repository(default_branch="main")

    assert repository.name == "project"
    assert repository.remote_url == REMOTE_URL
    assert repository.default_branch == "main"


def test_generates_uuid_automatically() -> None:
    repository = make_repository()

    assert isinstance(repository.id, UUID)


def test_status_defaults_to_pending() -> None:
    repository = make_repository()

    assert repository.status is RepositoryStatus.PENDING


def test_generates_timezone_aware_created_at() -> None:
    before = datetime.now(UTC)
    repository = make_repository()
    after = datetime.now(UTC)

    assert repository.created_at.utcoffset() == timedelta(0)
    assert before <= repository.created_at <= after


def test_default_branch_is_optional() -> None:
    repository = make_repository()

    assert repository.default_branch is None


def test_separate_instances_get_independent_ids_and_timestamps() -> None:
    first = make_repository()
    second = make_repository()

    assert first.id != second.id
    assert first.created_at is not second.created_at
    assert first.created_at <= second.created_at
