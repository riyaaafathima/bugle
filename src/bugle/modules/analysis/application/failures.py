from dataclasses import dataclass

from bugle.modules.code_intelligence.application.exceptions import FileDiscoveryError
from bugle.modules.repository.application import (
    InvalidRepositoryUrlError,
    RemoteRepositoryNotFoundError,
    RepositoryCloneError,
    RepositoryCloneTimeoutError,
    RepositoryNotFoundError,
    RepositoryTooLargeError,
    UnsupportedRepositoryUrlError,
    WorkspaceUnavailableError,
)


@dataclass(frozen=True, slots=True)
class JobFailure:
    """User-facing failure details. Messages are fixed text, never exception output."""

    code: str
    message: str


INVALID_REPOSITORY_URL = JobFailure(
    "invalid_repository_url", "The repository URL is invalid or not supported."
)
REPOSITORY_NOT_ACCESSIBLE = JobFailure(
    "repository_not_accessible",
    "The repository was not found or is not publicly accessible.",
)
CLONE_TIMEOUT = JobFailure("clone_timeout", "Cloning the repository timed out.")
REPOSITORY_TOO_LARGE = JobFailure(
    "repository_too_large", "The repository exceeds the maximum supported size."
)
CLONE_FAILED = JobFailure("clone_failed", "Failed to clone the repository.")
REPOSITORY_NOT_FOUND = JobFailure(
    "repository_not_found", "The repository is no longer registered."
)
WORKSPACE_UNAVAILABLE = JobFailure(
    "workspace_unavailable", "A workspace for this analysis is already in use."
)
DISCOVERY_FAILED = JobFailure(
    "discovery_failed", "The repository files could not be discovered."
)
INTERNAL_ERROR = JobFailure(
    "internal_error", "An internal error occurred while analysing the repository."
)
WORKER_LOST = JobFailure(
    "worker_lost",
    "The analysis worker stopped reporting heartbeats and the job was marked failed.",
)

# Subclasses must precede their base classes.
_FAILURES: tuple[
    tuple[type[Exception] | tuple[type[Exception], ...], JobFailure], ...
] = (
    (
        (InvalidRepositoryUrlError, UnsupportedRepositoryUrlError),
        INVALID_REPOSITORY_URL,
    ),
    (RemoteRepositoryNotFoundError, REPOSITORY_NOT_ACCESSIBLE),
    (RepositoryCloneTimeoutError, CLONE_TIMEOUT),
    (RepositoryTooLargeError, REPOSITORY_TOO_LARGE),
    (RepositoryCloneError, CLONE_FAILED),
    (RepositoryNotFoundError, REPOSITORY_NOT_FOUND),
    (WorkspaceUnavailableError, WORKSPACE_UNAVAILABLE),
    (FileDiscoveryError, DISCOVERY_FAILED),
)


def classify_failure(exc: Exception) -> JobFailure:
    for exception_types, failure in _FAILURES:
        if isinstance(exc, exception_types):
            return failure
    return INTERNAL_ERROR
