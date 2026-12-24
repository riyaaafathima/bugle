from uuid import UUID, uuid4

import pytest

from bugle.modules.repository.application import (
    GetRepository,
    RepositoryNotFoundError,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus


class InMemoryRepositoryStore:
    """Test double implementing RepositoryStore without a database."""

    def __init__(self, *repositories: Repository) -> None:
        self._by_id = {repository.id: repository for repository in repositories}

    def save(self, repository: Repository) -> None:
        self._by_id[repository.id] = repository

    def get_by_id(self, repository_id: UUID) -> Repository | None:
        return self._by_id.get(repository_id)

    def get_by_remote_url(self, remote_url: str) -> Repository | None:
        return next(
            (r for r in self._by_id.values() if r.remote_url == remote_url), None
        )


def test_get_returns_existing_repository() -> None:
    repository = Repository(
        name="payments-api",
        remote_url="https://github.com/acme/payments-api.git",
        default_branch="main",
        status=RepositoryStatus.READY,
    )
    use_case = GetRepository(InMemoryRepositoryStore(repository))

    assert use_case.get(repository.id) is repository


def test_get_raises_not_found_for_missing_repository() -> None:
    missing_id = uuid4()
    use_case = GetRepository(InMemoryRepositoryStore())

    with pytest.raises(RepositoryNotFoundError) as exc_info:
        use_case.get(missing_id)

    assert exc_info.value.repository_id == missing_id
    assert str(missing_id) in str(exc_info.value)
