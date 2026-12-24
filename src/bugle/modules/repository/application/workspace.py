from pathlib import Path
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID


class RepositoryWorkspace(Protocol):
    """Isolated clone destination owned by exactly one operation.

    The operation that creates a workspace owns it and must release it, ideally
    with ``with factory.create(...) as workspace:``. Leaving the block, normally
    or through an exception, removes the directory. The filesystem path is for
    internal use only.
    """

    @property
    def id(self) -> UUID: ...

    @property
    def path(self) -> Path: ...

    def cleanup(self) -> None: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class WorkspaceFactory(Protocol):
    """Allocate uniquely identified workspaces for clones.

    ``owner_id`` identifies the owning operation (later, an analysis job ID).
    Creation fails with ``WorkspaceUnavailableError`` if that owner already has a
    workspace, so one operation can never take over another's directory.
    """

    def create(self, owner_id: UUID | None = None) -> RepositoryWorkspace: ...
