from typing import Protocol
from uuid import UUID

from bugle.modules.repository.domain import Repository


class RepositoryStore(Protocol):
    """Persistence port for repository use cases."""

    def save(self, repository: Repository) -> None: ...

    def get_by_id(self, repository_id: UUID) -> Repository | None: ...

    def get_by_remote_url(self, remote_url: str) -> Repository | None: ...
