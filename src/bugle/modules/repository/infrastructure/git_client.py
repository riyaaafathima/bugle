from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from bugle.modules.repository.application.exceptions import (
    RemoteRepositoryNotFoundError,
    RepositoryCloneError,
    RepositoryCloneTimeoutError,
    UnsupportedRepositoryUrlError,
)

_SAFE_CLONE_MESSAGE = "Failed to clone the repository."
_SAFE_RESOLVE_MESSAGE = "Failed to resolve the cloned commit."
_COMMIT_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
# Credential prompts are disabled, so GitHub answers a missing or private
# repository with an authentication failure rather than a 404.
_REMOTE_NOT_FOUND_MARKERS = (
    "repository not found",
    "authentication failed",
    "could not read username",
    "terminal prompts disabled",
    "the requested url returned error: 403",
    "the requested url returned error: 404",
)
_GIT_OPTIONAL_ENV = (
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "TMPDIR",
    "TEMP",
    "TMP",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
)


class SubprocessGitClient:
    """Clone remotes with ``git`` without executing repository or hook code."""

    def __init__(
        self,
        *,
        timeout_seconds: int,
        allow_local: bool = False,
        git_executable: str = "git",
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._allow_local = allow_local
        self._git_executable = git_executable

    def clone(self, remote_url: str, destination: Path) -> None:
        if not self._allow_local and not remote_url.startswith("https://"):
            raise UnsupportedRepositoryUrlError("Only HTTPS GitHub URLs are supported.")
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bugle-git-template-") as template:
            command = self._clone_command(remote_url, destination, Path(template))
            try:
                completed = subprocess.run(
                    command,
                    check=False,
                    capture_output=True,
                    timeout=self._timeout_seconds,
                    env=_clone_environment(
                        allow_local=self._allow_local,
                        home=Path(template),
                    ),
                    cwd=template,
                    text=True,
                )
            except FileNotFoundError as exc:
                raise RepositoryCloneError() from exc
            except subprocess.TimeoutExpired as exc:
                raise RepositoryCloneTimeoutError() from exc
            if completed.returncode != 0:
                if _is_remote_not_found(completed.stderr):
                    raise RemoteRepositoryNotFoundError()
                raise RepositoryCloneError(_SAFE_CLONE_MESSAGE)

    def resolve_head(self, repository_path: Path) -> str:
        with tempfile.TemporaryDirectory(prefix="bugle-git-home-") as home:
            command = [
                self._git_executable,
                "-c",
                "core.hooksPath=/dev/null",
                "-C",
                str(repository_path),
                "rev-parse",
                "--verify",
                "--quiet",
                "HEAD^{commit}",
            ]
            try:
                completed = subprocess.run(
                    command,
                    check=False,
                    capture_output=True,
                    timeout=self._timeout_seconds,
                    env=_clone_environment(
                        allow_local=self._allow_local, home=Path(home)
                    ),
                    cwd=home,
                    text=True,
                )
            except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
                raise RepositoryCloneError(_SAFE_RESOLVE_MESSAGE) from exc
        commit_sha = completed.stdout.strip()
        if completed.returncode != 0 or not _COMMIT_SHA.match(commit_sha):
            raise RepositoryCloneError(_SAFE_RESOLVE_MESSAGE)
        return commit_sha

    def _clone_command(
        self, remote_url: str, destination: Path, template: Path
    ) -> list[str]:
        protocol_file = "user" if self._allow_local else "never"
        return [
            self._git_executable,
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            f"protocol.file.allow={protocol_file}",
            "-c",
            "submodule.recurse=false",
            "-c",
            "credential.helper=",
            "clone",
            "--quiet",
            "--template",
            str(template),
            "--",
            remote_url,
            str(destination),
        ]


def _is_remote_not_found(stderr: str | None) -> bool:
    lowered = (stderr or "").lower()
    return any(marker in lowered for marker in _REMOTE_NOT_FOUND_MARKERS)


def _clone_environment(*, allow_local: bool, home: Path) -> dict[str, str]:
    env: dict[str, str] = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "echo",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GCM_INTERACTIVE": "never",
        "GIT_ALLOW_PROTOCOL": "file:https" if allow_local else "https",
    }
    for key in _GIT_OPTIONAL_ENV:
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env
