from uuid import UUID

from bugle.modules.repository.application.exceptions import RepositoryNotFoundError
from bugle.modules.repository.application.repository_store import RepositoryStore
from bugle.modules.repository.domain import Repository


class GetRepository:
    """Retrieve a single tracked repository by its identifier."""

    def __init__(self, store: RepositoryStore) -> None:
        self._store = store

    def get(self, repository_id: UUID) -> Repository:
        repository = self._store.get_by_id(repository_id)
        if repository is None:
            raise RepositoryNotFoundError(repository_id)
        return repository
