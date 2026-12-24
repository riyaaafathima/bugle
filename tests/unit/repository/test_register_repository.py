from uuid import UUID

import pytest

from bugle.modules.repository.application import (
    DuplicateRepositoryError,
    InvalidRepositoryRegistrationError,
    InvalidRepositoryUrlError,
    RegisterRepository,
    UnsupportedRepositoryUrlError,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus

REMOTE_URL = "https://github.com/example/project.git"


class InMemoryRepositoryStore:
    """Test double implementing RepositoryStore without a database."""

    def __init__(self) -> None:
        self.saved: list[Repository] = []
        self._by_url: dict[str, Repository] = {}

    def seed(self, repository: Repository) -> None:
        self._by_url[repository.remote_url] = repository
        self.saved.append(repository)

    def save(self, repository: Repository) -> None:
        self.saved.append(repository)
        self._by_url[repository.remote_url] = repository

    def get_by_id(self, repository_id: UUID) -> Repository | None:
        return next((r for r in self.saved if r.id == repository_id), None)

    def get_by_remote_url(self, remote_url: str) -> Repository | None:
        return self._by_url.get(remote_url)


@pytest.fixture
def store() -> InMemoryRepositoryStore:
    return InMemoryRepositoryStore()


@pytest.fixture
def register(store: InMemoryRepositoryStore) -> RegisterRepository:
    return RegisterRepository(store)


def test_register_persists_and_returns_pending_repository(
    register: RegisterRepository, store: InMemoryRepositoryStore
) -> None:
    repository = register.register(name="project", remote_url=REMOTE_URL)

    assert isinstance(repository, Repository)
    assert repository.name == "project"
    assert repository.remote_url == REMOTE_URL
    assert repository.status is RepositoryStatus.PENDING
    assert repository.default_branch is None
    assert len(store.saved) == 1
    assert store.get_by_remote_url(REMOTE_URL) is repository


def test_register_strips_surrounding_whitespace(
    register: RegisterRepository,
) -> None:
    repository = register.register(
        name="  project  ",
        remote_url=f"  {REMOTE_URL}  ",
    )

    assert repository.name == "project"
    assert repository.remote_url == REMOTE_URL


@pytest.mark.parametrize(
    "remote_url",
    [
        "https://github.com/example/project",
        "https://github.com/example/project.git",
        "https://github.com/example/project/",
        "https://github.com/Example/Project",
    ],
)
def test_register_stores_canonical_url(
    register: RegisterRepository, store: InMemoryRepositoryStore, remote_url: str
) -> None:
    repository = register.register(remote_url=remote_url)

    assert repository.remote_url == REMOTE_URL
    assert store.saved == [repository]


def test_register_derives_name_from_canonical_url(
    register: RegisterRepository,
) -> None:
    repository = register.register(remote_url="https://github.com/Example/Project/")

    assert repository.name == "project"


def test_register_raises_when_remote_url_already_exists(
    register: RegisterRepository, store: InMemoryRepositoryStore
) -> None:
    existing = Repository(name="existing", remote_url=REMOTE_URL)
    store.seed(existing)

    with pytest.raises(
        DuplicateRepositoryError, match="already registered"
    ) as exc_info:
        register.register(name="other-name", remote_url=REMOTE_URL)

    assert exc_info.value.remote_url == REMOTE_URL
    assert len(store.saved) == 1


def test_register_detects_duplicates_across_url_variants(
    register: RegisterRepository, store: InMemoryRepositoryStore
) -> None:
    register.register(remote_url="https://github.com/example/project")

    with pytest.raises(DuplicateRepositoryError):
        register.register(remote_url="https://github.com/EXAMPLE/project.git/")

    assert len(store.saved) == 1


def test_register_rejects_empty_name(register: RegisterRepository) -> None:
    with pytest.raises(InvalidRepositoryRegistrationError, match="name"):
        register.register(name="   ", remote_url=REMOTE_URL)


def test_register_rejects_empty_remote_url(register: RegisterRepository) -> None:
    with pytest.raises(InvalidRepositoryRegistrationError, match="Remote URL"):
        register.register(name="project", remote_url="  ")


@pytest.mark.parametrize(
    ("remote_url", "error"),
    [
        ("not a url", InvalidRepositoryUrlError),
        ("file:///tmp/project.git", InvalidRepositoryUrlError),
        (
            "https://user:ghp_secret@github.com/example/project.git",
            InvalidRepositoryUrlError,
        ),
        ("http://github.com/example/project.git", UnsupportedRepositoryUrlError),
        ("git@github.com:example/project.git", UnsupportedRepositoryUrlError),
        ("https://gitlab.com/example/project.git", UnsupportedRepositoryUrlError),
    ],
)
def test_register_rejects_url_before_persisting(
    register: RegisterRepository,
    store: InMemoryRepositoryStore,
    remote_url: str,
    error: type[Exception],
) -> None:
    with pytest.raises(error) as exc_info:
        register.register(remote_url=remote_url)

    assert "ghp_secret" not in str(exc_info.value)
    assert store.saved == []
