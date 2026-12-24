import os
import subprocess
from pathlib import Path

import pytest

from bugle.modules.repository.application import (
    CloneRepository,
    InvalidRepositoryUrlError,
    RepositoryCloneError,
    RepositoryTooLargeError,
    UnsupportedRepositoryUrlError,
)
from bugle.modules.repository.infrastructure import (
    SubprocessGitClient,
    TemporaryWorkspaceFactory,
)

REMOTE_URL = "https://github.com/acme/payments-api"
CANONICAL_URL = "https://github.com/acme/payments-api.git"
MAX_BYTES = 10 * 1024 * 1024

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "Bugle Test",
    "GIT_AUTHOR_EMAIL": "bugle@example.test",
    "GIT_COMMITTER_NAME": "Bugle Test",
    "GIT_COMMITTER_EMAIL": "bugle@example.test",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, env=GIT_ENV
    )


def create_local_repository(root: Path) -> Path:
    root.mkdir(parents=True)
    _git("init", "-b", "main", cwd=root)
    (root / "README.md").write_text("payments api\n", encoding="utf-8")
    _git("add", ".", cwd=root)
    _git("commit", "-m", "init", cwd=root)
    return root


class LocalMirrorGitClient:
    """Clones a local repository whenever the canonical GitHub URL is requested.

    The real ``SubprocessGitClient`` does the clone, so ``CloneRepository`` keeps
    its GitHub-only URL validation while tests stay offline.
    """

    def __init__(self, mirrors: dict[str, Path]) -> None:
        self._mirrors = mirrors
        self._git = SubprocessGitClient(timeout_seconds=30, allow_local=True)
        self.calls: list[str] = []

    def clone(self, remote_url: str, destination: Path) -> None:
        self.calls.append(remote_url)
        source = self._mirrors.get(remote_url, destination.parent / "missing-repo")
        self._git.clone(str(source), destination)


class FailingProcessingError(Exception):
    pass


@pytest.fixture
def workspaces(tmp_path: Path) -> TemporaryWorkspaceFactory:
    return TemporaryWorkspaceFactory(root=tmp_path / "workspaces")


@pytest.fixture
def git_client(tmp_path: Path) -> LocalMirrorGitClient:
    source = create_local_repository(tmp_path / "source")
    return LocalMirrorGitClient({CANONICAL_URL: source})


def _workspace_entries(tmp_path: Path) -> list[Path]:
    root = tmp_path / "workspaces"
    return list(root.iterdir()) if root.exists() else []


def test_successful_clone_is_removed_when_owner_releases_workspace(
    tmp_path: Path,
    workspaces: TemporaryWorkspaceFactory,
    git_client: LocalMirrorGitClient,
) -> None:
    use_case = CloneRepository(git_client, max_bytes=MAX_BYTES)

    with workspaces.create() as workspace:
        result = use_case.clone(REMOTE_URL, workspace)

        assert result.normalized_url == CANONICAL_URL
        assert result.workspace_id == workspace.id
        assert result.workspace_path == workspace.path
        assert (workspace.path / "README.md").read_text(encoding="utf-8") == (
            "payments api\n"
        )
        assert (workspace.path / ".git").is_dir()

    assert git_client.calls == [CANONICAL_URL]
    assert _workspace_entries(tmp_path) == []


def test_clone_failure_is_cleaned_up_by_owner(
    tmp_path: Path, workspaces: TemporaryWorkspaceFactory
) -> None:
    use_case = CloneRepository(LocalMirrorGitClient({}), max_bytes=MAX_BYTES)

    with pytest.raises(RepositoryCloneError), workspaces.create() as workspace:
        use_case.clone(REMOTE_URL, workspace)

    assert _workspace_entries(tmp_path) == []


def test_exception_during_processing_cleans_up_cloned_workspace(
    tmp_path: Path,
    workspaces: TemporaryWorkspaceFactory,
    git_client: LocalMirrorGitClient,
) -> None:
    use_case = CloneRepository(git_client, max_bytes=MAX_BYTES)

    with pytest.raises(FailingProcessingError), workspaces.create() as workspace:
        use_case.clone(REMOTE_URL, workspace)
        raise FailingProcessingError()

    assert _workspace_entries(tmp_path) == []


def test_oversized_clone_is_cleaned_up_by_owner(
    tmp_path: Path,
    workspaces: TemporaryWorkspaceFactory,
    git_client: LocalMirrorGitClient,
) -> None:
    use_case = CloneRepository(git_client, max_bytes=16)

    with pytest.raises(RepositoryTooLargeError), workspaces.create() as workspace:
        use_case.clone(REMOTE_URL, workspace)

    assert _workspace_entries(tmp_path) == []


def test_clone_leaves_failed_workspace_to_its_owner(
    workspaces: TemporaryWorkspaceFactory,
) -> None:
    use_case = CloneRepository(LocalMirrorGitClient({}), max_bytes=MAX_BYTES)
    workspace = workspaces.create()

    with pytest.raises(RepositoryCloneError):
        use_case.clone(REMOTE_URL, workspace)

    assert workspace.path.exists()
    workspace.cleanup()
    assert not workspace.path.exists()


@pytest.mark.parametrize(
    ("remote_url", "error"),
    [
        ("/etc/passwd", InvalidRepositoryUrlError),
        ("file:///tmp/payments-api.git", InvalidRepositoryUrlError),
        ("git://github.com/acme/payments-api.git", UnsupportedRepositoryUrlError),
        ("https://gitlab.com/acme/payments-api.git", UnsupportedRepositoryUrlError),
    ],
)
def test_rejects_url_before_invoking_git(
    tmp_path: Path,
    workspaces: TemporaryWorkspaceFactory,
    git_client: LocalMirrorGitClient,
    remote_url: str,
    error: type[Exception],
) -> None:
    use_case = CloneRepository(git_client, max_bytes=MAX_BYTES)

    with pytest.raises(error), workspaces.create() as workspace:
        use_case.clone(remote_url, workspace)

    assert git_client.calls == []
    assert _workspace_entries(tmp_path) == []


def test_separate_workspaces_are_isolated(
    workspaces: TemporaryWorkspaceFactory,
    git_client: LocalMirrorGitClient,
) -> None:
    use_case = CloneRepository(git_client, max_bytes=MAX_BYTES)

    with workspaces.create() as first, workspaces.create() as second:
        use_case.clone(REMOTE_URL, first)
        use_case.clone(REMOTE_URL, second)
        (first.path / "README.md").write_text("changed\n", encoding="utf-8")

        assert first.path != second.path
        assert (second.path / "README.md").read_text(encoding="utf-8") == (
            "payments api\n"
        )

        first.cleanup()
        assert not first.path.exists()
        assert (second.path / ".git").is_dir()

    assert not second.path.exists()
