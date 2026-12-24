import os
import stat
from pathlib import Path

from bugle.modules.code_intelligence.application.exceptions import SourceReadError

_NO_FOLLOW = getattr(os, "O_NOFOLLOW", 0)
FILE_FLAGS = os.O_RDONLY | _NO_FOLLOW | getattr(os, "O_NONBLOCK", 0)
DIRECTORY_FLAGS = os.O_RDONLY | _NO_FOLLOW | getattr(os, "O_DIRECTORY", 0)
_READ_CHUNK_BYTES = 64 * 1024


def read_workspace_file(root: Path, relative_path: str, *, max_bytes: int) -> bytes:
    """Read a regular file below ``root`` without following any symlink.

    Each path component is opened relative to its parent with ``O_NOFOLLOW``,
    so the read cannot leave the workspace. Raises ``SourceReadError`` for
    unsafe paths, non-regular files, files over ``max_bytes`` and I/O errors.
    """
    parts = relative_path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise SourceReadError()
    file_fd = _open_below(root, parts)
    try:
        status = os.fstat(file_fd)
        if not stat.S_ISREG(status.st_mode) or status.st_size > max_bytes:
            raise SourceReadError()
        return _read_at_most(file_fd, max_bytes)
    except OSError as exc:
        raise SourceReadError() from exc
    finally:
        os.close(file_fd)


def _open_below(root: Path, parts: list[str]) -> int:
    try:
        directory_fd = os.open(root, DIRECTORY_FLAGS)
    except OSError as exc:
        raise SourceReadError() from exc
    try:
        for part in parts[:-1]:
            child_fd = os.open(part, DIRECTORY_FLAGS, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = child_fd
        return os.open(parts[-1], FILE_FLAGS, dir_fd=directory_fd)
    except OSError as exc:
        raise SourceReadError() from exc
    finally:
        os.close(directory_fd)


def _read_at_most(file_fd: int, max_bytes: int) -> bytes:
    # The file may grow after fstat, so the limit is enforced on bytes read.
    chunks: list[bytes] = []
    remaining = max_bytes + 1
    while remaining > 0:
        chunk = os.read(file_fd, min(_READ_CHUNK_BYTES, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    if remaining <= 0:
        raise SourceReadError()
    return b"".join(chunks)
