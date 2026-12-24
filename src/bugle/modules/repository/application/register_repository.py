from bugle.modules.repository.application.exceptions import (
    DuplicateRepositoryError,
    InvalidRepositoryRegistrationError,
)
from bugle.modules.repository.application.remote_url import normalize_github_clone_url
from bugle.modules.repository.application.repository_store import RepositoryStore
from bugle.modules.repository.domain import Repository


class RegisterRepository:
    """Register a new tracked repository by its public GitHub HTTPS URL."""

    def __init__(self, store: RepositoryStore) -> None:
        self._store = store

    def register(self, *, remote_url: str, name: str | None = None) -> Repository:
        """Validate, canonicalize and persist a repository.

        Raises ``InvalidRepositoryUrlError`` or ``UnsupportedRepositoryUrlError``
        for rejected URLs before anything is persisted. When ``name`` is omitted
        it is derived from the canonical URL.
        """
        if not remote_url.strip():
            raise InvalidRepositoryRegistrationError("Remote URL must not be empty.")

        canonical_url = normalize_github_clone_url(remote_url)
        normalized_name = (
            name if name is not None else _repository_name(canonical_url)
        ).strip()
        if not normalized_name:
            raise InvalidRepositoryRegistrationError(
                "Repository name must not be empty."
            )

        if self._store.get_by_remote_url(canonical_url) is not None:
            raise DuplicateRepositoryError(canonical_url)

        repository = Repository(name=normalized_name, remote_url=canonical_url)
        self._store.save(repository)
        return repository


def _repository_name(canonical_url: str) -> str:
    return canonical_url.removesuffix(".git").rsplit("/", 1)[-1]
