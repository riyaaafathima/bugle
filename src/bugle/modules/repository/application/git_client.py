from pathlib import Path
from typing import Protocol


class GitClient(Protocol):
    """Clone a Git remote into a destination directory without running repo code."""

    def clone(self, remote_url: str, destination: Path) -> None: ...


class CommitResolver(Protocol):
    """Resolve the commit checked out in a local clone."""

    def resolve_head(self, repository_path: Path) -> str:
        """Return the full lowercase hex object ID of ``HEAD``.

        Raises ``RepositoryCloneError`` if it cannot be resolved, for example
        because the repository has no commits.
        """
        ...
