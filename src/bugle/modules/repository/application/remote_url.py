from __future__ import annotations

import ipaddress
import re
from urllib.parse import unquote, urlparse

from bugle.modules.repository.application.exceptions import (
    InvalidRepositoryUrlError,
    UnsupportedRepositoryUrlError,
)

GITHUB_HOST = "github.com"
_MAX_URL_LENGTH = 2048
_OWNER_OR_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_LOCAL_PATH_PREFIXES = ("/", "./", "../", "~", "file:", "file://")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def normalize_github_clone_url(remote_url: str) -> str:
    """Return a canonical public GitHub HTTPS clone URL.

    Accepts ``https://github.com/owner/repo`` with an optional ``.git`` suffix
    and trailing slash. Rejects credentials, non-HTTPS schemes, local paths,
    and hosts other than github.com. Owner and repository are lowercased because
    GitHub resolves them case-insensitively, so the result is a stable identity.
    """
    candidate = remote_url.strip()
    if not candidate:
        raise InvalidRepositoryUrlError("Remote URL must not be empty.")
    if len(candidate) > _MAX_URL_LENGTH:
        raise InvalidRepositoryUrlError("Remote URL is too long.")
    if _is_local_filesystem_path(candidate):
        raise InvalidRepositoryUrlError(
            "Local filesystem paths are not allowed as remote URLs."
        )
    if _is_scp_style_git_url(candidate):
        raise UnsupportedRepositoryUrlError("Only HTTPS GitHub URLs are supported.")

    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    if scheme != "https":
        if scheme:
            raise UnsupportedRepositoryUrlError("Only HTTPS GitHub URLs are supported.")
        raise InvalidRepositoryUrlError("Remote URL is not a valid HTTPS URL.")

    if parsed.username is not None or parsed.password is not None:
        raise InvalidRepositoryUrlError("Remote URLs must not include credentials.")
    if parsed.query or parsed.params or parsed.fragment:
        raise InvalidRepositoryUrlError(
            "Remote URLs must not include query or fragment."
        )
    if parsed.port not in (None, 443):
        raise UnsupportedRepositoryUrlError(
            "Remote URLs must use the default HTTPS port."
        )

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise InvalidRepositoryUrlError("Remote URL is not a valid HTTPS URL.")
    if _is_ip_address(hostname) or _is_blocked_network_host(hostname):
        raise UnsupportedRepositoryUrlError(
            "Remote URLs must not target private or internal network addresses."
        )
    if hostname != GITHUB_HOST:
        raise UnsupportedRepositoryUrlError(
            "Only public github.com HTTPS URLs are supported."
        )

    owner, repo = _owner_and_repo(parsed.path)
    return f"https://{GITHUB_HOST}/{owner.lower()}/{repo.lower()}.git"


def _is_local_filesystem_path(candidate: str) -> bool:
    lowered = candidate.lower()
    if lowered.startswith(_LOCAL_PATH_PREFIXES):
        return True
    if _WINDOWS_DRIVE.match(candidate):
        return True
    parsed = urlparse(candidate)
    return parsed.scheme.lower() == "file"


def _is_scp_style_git_url(candidate: str) -> bool:
    return re.match(r"^[\w.-]+@[\w.-]+:", candidate) is not None


def _is_ip_address(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def _is_blocked_network_host(hostname: str) -> bool:
    if hostname in {"localhost", "localhost.localdomain"}:
        return True
    return hostname.endswith((".internal", ".local"))


def _owner_and_repo(path: str) -> tuple[str, str]:
    decoded = unquote(path).strip()
    segments = [segment for segment in decoded.split("/") if segment]
    if len(segments) != 2:
        raise InvalidRepositoryUrlError(
            "Remote URL must be https://github.com/<owner>/<repository>."
        )
    owner, repo = segments
    repo = repo.removesuffix(".git")
    if owner in {".", ".."} or repo in {".", ".."}:
        raise InvalidRepositoryUrlError("Remote URL contains an invalid path segment.")
    if not _OWNER_OR_REPO.match(owner) or not _OWNER_OR_REPO.match(repo):
        raise InvalidRepositoryUrlError(
            "Remote URL contains an invalid repository path."
        )
    return owner, repo
