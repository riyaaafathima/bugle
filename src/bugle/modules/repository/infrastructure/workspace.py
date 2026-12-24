from __future__ import annotations

import logging
import os
import shutil
import stat
import tempfile
from pathlib import Path
from types import TracebackType
from typing import Self
from uuid import UUID, uuid4

from bugle.modules.repository.application.exceptions import WorkspaceUnavailableError

WORKSPACE_PREFIX = "job-"

logger = logging.getLogger(__name__)


class TemporaryRepositoryWorkspace:
    """Private directory used as a clone destination, removed on cleanup."""

    def __init__(self, workspace_id: UUID, path: Path) -> None:
        self._id = workspace_id
        self._path = path

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def path(self) -> Path:
        return self._path

    def cleanup(self) -> None:
        """Remove the workspace. Safe to call repeatedly or on partial contents."""
        path = self._path
        if path.is_symlink():
            path.unlink()
            return
        if not path.exists():
            return
        try:
            shutil.rmtree(path)
        except PermissionError:
            _make_tree_removable(path)
            shutil.rmtree(path)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.cleanup()
        except Exception:
            if exc is None:
                raise
            # Never mask the original failure with a cleanup failure.
            logger.exception("Failed to clean up workspace %s", self._id)


class TemporaryWorkspaceFactory:
    """Allocate ``<root>/job-<owner_id>`` workspaces, one per owning operation."""

    def __init__(self, root: Path | None = None) -> None:
        self._root = Path(root) if root is not None else _default_root()

    def create(self, owner_id: UUID | None = None) -> TemporaryRepositoryWorkspace:
        workspace_id = owner_id if owner_id is not None else uuid4()
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self._root / f"{WORKSPACE_PREFIX}{workspace_id}"
        try:
            path.mkdir(mode=0o700)
        except FileExistsError as exc:
            raise WorkspaceUnavailableError(workspace_id) from exc
        return TemporaryRepositoryWorkspace(workspace_id=workspace_id, path=path)


def _default_root() -> Path:
    return Path(tempfile.gettempdir()) / "bugle-workspaces"


def _make_tree_removable(root: Path) -> None:
    """Grant the owner write access throughout ``root`` without following symlinks.

    Read-only directories block deleting their entries, and read-only files block
    deletion on Windows; both can appear in cloned repositories.
    """
    os.chmod(root, stat.S_IRWXU)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            child = Path(dirpath, name)
            if not child.is_symlink():
                os.chmod(child, stat.S_IRWXU)
        for name in filenames:
            child = Path(dirpath, name)
            if not child.is_symlink():
                os.chmod(child, stat.S_IRUSR | stat.S_IWUSR)
