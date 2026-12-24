import os
import stat
from pathlib import Path
from uuid import uuid4

import pytest

from bugle.modules.repository.application import WorkspaceUnavailableError
from bugle.modules.repository.infrastructure import (
    TemporaryRepositoryWorkspace,
    TemporaryWorkspaceFactory,
)

requires_permission_checks = pytest.mark.skipif(
    os.name != "posix" or os.geteuid() == 0,
    reason="POSIX permissions are not enforced for root",
)


@pytest.fixture
def factory(tmp_path: Path) -> TemporaryWorkspaceFactory:
    return TemporaryWorkspaceFactory(root=tmp_path / "workspaces")


def test_creates_unique_workspace_paths(factory: TemporaryWorkspaceFactory) -> None:
    first = factory.create()
    second = factory.create()

    assert first.id != second.id
    assert first.path != second.path
    assert first.path.is_dir()
    assert second.path.is_dir()
    assert first.path.parent == second.path.parent
    assert str(first.id) in first.path.name
    assert str(second.id) in second.path.name


def test_names_workspace_after_its_owner(
    factory: TemporaryWorkspaceFactory, tmp_path: Path
) -> None:
    owner_id = uuid4()

    workspace = factory.create(owner_id)

    assert workspace.id == owner_id
    assert workspace.path == tmp_path / "workspaces" / f"job-{owner_id}"
    assert stat.S_IMODE(workspace.path.stat().st_mode) & 0o077 == 0


def test_refuses_workspace_owned_by_another_operation(
    factory: TemporaryWorkspaceFactory,
) -> None:
    owner_id = uuid4()
    running = factory.create(owner_id)
    (running.path / "in-progress.txt").write_text("busy\n", encoding="utf-8")

    with pytest.raises(WorkspaceUnavailableError) as exc_info:
        factory.create(owner_id)

    assert exc_info.value.owner_id == owner_id
    assert (running.path / "in-progress.txt").read_text(encoding="utf-8") == "busy\n"


def test_owner_can_create_a_new_workspace_after_cleanup(
    factory: TemporaryWorkspaceFactory,
) -> None:
    owner_id = uuid4()
    factory.create(owner_id).cleanup()

    assert factory.create(owner_id).path.is_dir()


def test_cleanup_removes_workspace_contents(factory: TemporaryWorkspaceFactory) -> None:
    workspace = factory.create()
    nested = workspace.path / "src" / "app.py"
    nested.parent.mkdir(parents=True)
    nested.write_text("print('hi')\n", encoding="utf-8")

    workspace.cleanup()

    assert not workspace.path.exists()


def test_cleanup_is_idempotent(factory: TemporaryWorkspaceFactory) -> None:
    workspace = factory.create()

    workspace.cleanup()
    workspace.cleanup()

    assert not workspace.path.exists()


def test_context_manager_cleans_up_after_success(
    factory: TemporaryWorkspaceFactory,
) -> None:
    with factory.create() as workspace:
        (workspace.path / "result.txt").write_text("done\n", encoding="utf-8")
        assert workspace.path.is_dir()

    assert not workspace.path.exists()


def test_context_manager_cleans_up_after_exception(
    factory: TemporaryWorkspaceFactory,
) -> None:
    workspace = factory.create()

    with pytest.raises(RuntimeError, match="processing failed"), workspace:
        (workspace.path / "partial.txt").write_text("half\n", encoding="utf-8")
        raise RuntimeError("processing failed")

    assert not workspace.path.exists()


def test_context_manager_keeps_original_error_when_cleanup_fails(
    factory: TemporaryWorkspaceFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_cleanup(self: TemporaryRepositoryWorkspace) -> None:
        raise OSError("disk unavailable")

    monkeypatch.setattr(TemporaryRepositoryWorkspace, "cleanup", failing_cleanup)

    with pytest.raises(RuntimeError, match="processing failed"), factory.create():
        raise RuntimeError("processing failed")


def test_context_manager_reports_cleanup_failure_after_success(
    factory: TemporaryWorkspaceFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_cleanup(self: TemporaryRepositoryWorkspace) -> None:
        raise OSError("disk unavailable")

    monkeypatch.setattr(TemporaryRepositoryWorkspace, "cleanup", failing_cleanup)

    with pytest.raises(OSError, match="disk unavailable"), factory.create():
        pass


@requires_permission_checks
def test_cleanup_removes_read_only_files_and_directories(
    factory: TemporaryWorkspaceFactory,
) -> None:
    workspace = factory.create()
    objects = workspace.path / ".git" / "objects" / "ab"
    objects.mkdir(parents=True)
    packed = objects / "cdef"
    packed.write_bytes(b"blob")
    packed.chmod(0o444)
    objects.chmod(0o555)
    (workspace.path / ".git" / "objects").chmod(0o500)

    workspace.cleanup()

    assert not workspace.path.exists()


@requires_permission_checks
def test_cleanup_does_not_follow_symlinks_out_of_the_workspace(
    factory: TemporaryWorkspaceFactory, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "keep.txt"
    secret.write_text("keep\n", encoding="utf-8")
    outside.chmod(0o555)
    workspace = factory.create()
    (workspace.path / "link").symlink_to(outside, target_is_directory=True)
    locked = workspace.path / "locked"
    locked.mkdir()
    (locked / "file.txt").write_text("x\n", encoding="utf-8")
    locked.chmod(0o500)

    workspace.cleanup()

    assert not workspace.path.exists()
    assert secret.read_text(encoding="utf-8") == "keep\n"
    assert stat.S_IMODE(outside.stat().st_mode) == 0o555
    outside.chmod(0o755)


def test_cleanup_handles_partially_created_workspace(
    factory: TemporaryWorkspaceFactory,
) -> None:
    workspace = factory.create()
    (workspace.path / ".git").mkdir()
    (workspace.path / ".git" / "HEAD.lock").write_text("", encoding="utf-8")

    workspace.cleanup()

    assert not workspace.path.exists()


def test_cleanup_handles_workspace_removed_externally(
    factory: TemporaryWorkspaceFactory,
) -> None:
    workspace = factory.create()
    workspace.path.rmdir()

    workspace.cleanup()

    assert not workspace.path.exists()


def test_cleanup_only_affects_its_own_workspace(
    factory: TemporaryWorkspaceFactory,
) -> None:
    first = factory.create()
    second = factory.create()
    (second.path / "data.txt").write_text("second\n", encoding="utf-8")

    with first:
        (first.path / "data.txt").write_text("first\n", encoding="utf-8")

    assert not first.path.exists()
    assert (second.path / "data.txt").read_text(encoding="utf-8") == "second\n"
    second.cleanup()
