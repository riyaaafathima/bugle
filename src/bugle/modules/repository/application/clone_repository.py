from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from bugle.modules.repository.application.exceptions import (
    RepositoryCloneError,
    RepositoryTooLargeError,
)
from bugle.modules.repository.application.git_client import GitClient
from bugle.modules.repository.application.remote_url import normalize_github_clone_url
from bugle.modules.repository.application.workspace import RepositoryWorkspace


@dataclass(frozen=True, slots=True)
class ClonedRepository:
    """Internal clone result. Never include ``workspace_path`` in public APIs."""

    workspace_id: UUID
    normalized_url: str
    workspace_path: Path


class CloneRepository:
    """Clone a validated public GitHub repository into a caller-owned workspace.

    The caller creates the workspace and is responsible for releasing it, after
    both success and failure::

        with workspaces.create(owner_id) as workspace:
            cloned = clone_repository.clone(remote_url, workspace)
            ...  # process the clone

    On failure the workspace may contain partial content; it is left for the
    owner to clean up rather than removed here.
    """

    def __init__(self, git_client: GitClient, *, max_bytes: int) -> None:
        self._git_client = git_client
        self._max_bytes = max_bytes

    def clone(
        self, remote_url: str, workspace: RepositoryWorkspace
    ) -> ClonedRepository:
        normalized_url = normalize_github_clone_url(remote_url)
        self._git_client.clone(normalized_url, workspace.path)
        _assert_within_size_limit(workspace.path, self._max_bytes)
        return ClonedRepository(
            workspace_id=workspace.id,
            normalized_url=normalized_url,
            workspace_path=workspace.path,
        )


def _assert_within_size_limit(root: Path, max_bytes: int) -> None:
    if _directory_size(root) <= max_bytes:
        return
    raise RepositoryTooLargeError()


def _directory_size(root: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            total += path.stat(follow_symlinks=False).st_size
        except OSError as exc:
            raise RepositoryCloneError() from exc
    return total
