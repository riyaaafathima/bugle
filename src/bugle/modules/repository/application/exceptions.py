from uuid import UUID


class RepositoryApplicationError(Exception):
    """Base error for repository application logic."""


class DuplicateRepositoryError(RepositoryApplicationError):
    """Raised when a repository with the same remote URL is already registered."""

    def __init__(self, remote_url: str) -> None:
        self.remote_url = remote_url
        super().__init__(
            f"A repository with remote URL {remote_url!r} is already registered."
        )


class RepositoryNotFoundError(RepositoryApplicationError):
    """Raised when no repository exists for the requested identifier."""

    def __init__(self, repository_id: UUID) -> None:
        self.repository_id = repository_id
        super().__init__(f"Repository {repository_id} was not found.")


class InvalidRepositoryRegistrationError(RepositoryApplicationError):
    """Raised when registration input fails basic validation."""


class InvalidRepositoryUrlError(RepositoryApplicationError):
    """Raised when a remote URL is malformed or is a local filesystem path."""


class UnsupportedRepositoryUrlError(RepositoryApplicationError):
    """Raised when a remote URL uses a protocol or host that is not allowed."""


class WorkspaceUnavailableError(RepositoryApplicationError):
    """Raised when a workspace for the requested owner already exists."""

    def __init__(self, owner_id: UUID) -> None:
        self.owner_id = owner_id
        super().__init__(f"A workspace for {owner_id} is already in use.")


class RepositoryCloneError(RepositoryApplicationError):
    """Raised when cloning fails after the remote URL has been accepted."""

    def __init__(self, message: str = "Failed to clone the repository.") -> None:
        super().__init__(message)


class RemoteRepositoryNotFoundError(RepositoryCloneError):
    """Raised when the remote does not exist or requires credentials (is private)."""

    def __init__(self) -> None:
        super().__init__("The repository was not found or is not publicly accessible.")


class RepositoryCloneTimeoutError(RepositoryCloneError):
    """Raised when a clone exceeds the configured time limit."""

    def __init__(self) -> None:
        super().__init__("Repository clone timed out.")


class RepositoryTooLargeError(RepositoryCloneError):
    """Raised when a cloned workspace exceeds the configured size limit."""

    def __init__(self) -> None:
        super().__init__("Repository exceeds the configured size limit.")
