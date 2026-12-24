from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from bugle.modules.repository.application import (
    RemoteRepositoryNotFoundError,
    RepositoryCloneError,
    RepositoryCloneTimeoutError,
    UnsupportedRepositoryUrlError,
)
from bugle.modules.repository.infrastructure import (
    SubprocessGitClient,
    TemporaryWorkspaceFactory,
)

GIT_IDENTITY_ENV = {
    "GIT_AUTHOR_NAME": "Bugle Test",
    "GIT_AUTHOR_EMAIL": "bugle@example.test",
    "GIT_COMMITTER_NAME": "Bugle Test",
    "GIT_COMMITTER_EMAIL": "bugle@example.test",
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _run_git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_IDENTITY_ENV},
    )


def create_local_git_repository(
    root: Path,
    *,
    filename: str = "README.md",
    contents: str = "hello from bugle\n",
    install_checkout_hook: bool = False,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _run_git("init", "-b", "main", cwd=root)
    (root / filename).write_text(contents, encoding="utf-8")
    if install_checkout_hook:
        hooks = root / ".git" / "hooks"
        hooks.mkdir(parents=True, exist_ok=True)
        hook = hooks / "post-checkout"
        hook.write_text(
            '#!/bin/sh\nprintf "hook-ran\\n" > "$GIT_WORK_TREE/HOOK_RAN"\n',
            encoding="utf-8",
        )
        hook.chmod(0o755)
    _run_git("add", ".", cwd=root)
    _run_git("commit", "-m", "init", cwd=root)
    return root


def test_clones_a_local_git_repository_into_a_workspace(tmp_path: Path) -> None:
    source = create_local_git_repository(tmp_path / "source")
    workspace = TemporaryWorkspaceFactory(root=tmp_path / "workspaces").create()
    client = SubprocessGitClient(timeout_seconds=30, allow_local=True)

    client.clone(str(source), workspace.path)

    assert (workspace.path / "README.md").read_text(encoding="utf-8") == (
        "hello from bugle\n"
    )
    assert (workspace.path / ".git").is_dir()

    workspace.cleanup()
    assert not workspace.path.exists()


def test_clone_does_not_execute_repository_hooks(tmp_path: Path) -> None:
    source = create_local_git_repository(
        tmp_path / "source",
        install_checkout_hook=True,
    )
    (source / "pwn.sh").write_text("#!/bin/sh\necho pwned\n", encoding="utf-8")
    _run_git("add", "pwn.sh", cwd=source)
    _run_git("commit", "-m", "add unused script", cwd=source)
    dest = tmp_path / "clone"
    dest.mkdir()
    client = SubprocessGitClient(timeout_seconds=30, allow_local=True)

    client.clone(str(source), dest)

    assert not (dest / "HOOK_RAN").exists()
    assert (dest / "pwn.sh").is_file()
    assert not (dest / ".git" / "hooks" / "post-checkout").exists()


def test_clone_failure_uses_a_generic_error(tmp_path: Path) -> None:
    dest = tmp_path / "clone"
    dest.mkdir()
    client = SubprocessGitClient(timeout_seconds=30, allow_local=True)

    with pytest.raises(RepositoryCloneError, match="Failed to clone the repository"):
        client.clone(str(tmp_path / "not-a-repo"), dest)


def test_clone_failure_does_not_expose_git_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    leaked = "fatal: https://x-access-token:ghs_leaked@github.com/acme/secret.git"

    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            ["git", "clone"],
            returncode=128,
            stdout="",
            stderr=leaked,
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    client = SubprocessGitClient(timeout_seconds=5, allow_local=True)

    with pytest.raises(RepositoryCloneError) as exc_info:
        client.clone("https://github.com/acme/secret.git", tmp_path / "dest")

    message = str(exc_info.value)
    assert "ghs_leaked" not in message
    assert "x-access-token" not in message
    assert leaked not in message


def test_clone_timeout_is_an_application_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    client = SubprocessGitClient(timeout_seconds=1, allow_local=True)

    with pytest.raises(RepositoryCloneTimeoutError):
        client.clone(str(tmp_path / "source"), tmp_path / "dest")


def test_production_client_rejects_non_https_urls(tmp_path: Path) -> None:
    client = SubprocessGitClient(timeout_seconds=5, allow_local=False)

    with pytest.raises(UnsupportedRepositoryUrlError):
        client.clone("/tmp/payments-api.git", tmp_path / "dest")


@pytest.mark.parametrize(
    "stderr",
    [
        (
            "remote: Invalid username or token.\n"
            "fatal: Authentication failed for 'https://github.com/acme/secret.git/'"
        ),
        (
            "remote: Repository not found.\n"
            "fatal: repository 'https://github.com/acme/secret.git/' not found"
        ),
        (
            "fatal: could not read Username for 'https://github.com': "
            "terminal prompts disabled"
        ),
    ],
    ids=["authentication-failed", "repository-not-found", "prompt-disabled"],
)
def test_missing_or_private_remote_is_reported_without_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stderr: str
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            ["git", "clone"], returncode=128, stdout="", stderr=stderr
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    client = SubprocessGitClient(timeout_seconds=5)

    with pytest.raises(RemoteRepositoryNotFoundError) as exc_info:
        client.clone("https://github.com/acme/secret.git", tmp_path / "dest")

    assert str(exc_info.value) == (
        "The repository was not found or is not publicly accessible."
    )
    assert "acme/secret" not in str(exc_info.value)


def test_resolve_head_returns_the_cloned_commit(tmp_path: Path) -> None:
    source = create_local_git_repository(tmp_path / "source")
    expected = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=source,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    dest = tmp_path / "clone"
    client = SubprocessGitClient(timeout_seconds=30, allow_local=True)
    client.clone(str(source), dest)

    assert client.resolve_head(dest) == expected


def test_resolve_head_fails_safely_for_repository_without_commits(
    tmp_path: Path,
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    _run_git("init", "-b", "main", cwd=empty)
    client = SubprocessGitClient(timeout_seconds=30, allow_local=True)

    with pytest.raises(RepositoryCloneError) as exc_info:
        client.resolve_head(empty)

    assert str(exc_info.value) == "Failed to resolve the cloned commit."
    assert str(empty) not in str(exc_info.value)
