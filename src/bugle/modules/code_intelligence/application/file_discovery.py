import errno
import os
import stat
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from types import MappingProxyType

from bugle.modules.code_intelligence.application.exceptions import FileDiscoveryError
from bugle.modules.code_intelligence.domain import (
    BINARY_SNIFF_BYTES,
    DiscoveredFile,
    DiscoveryResult,
    ExclusionRules,
    Language,
    SkippedPath,
    SkipReason,
    detect_language,
    file_extension,
    looks_binary,
)
from bugle.modules.repository.application import RepositoryWorkspace

DEFAULT_MAX_FILE_SIZE_BYTES = 1024 * 1024
DEFAULT_MAX_FILES = 100_000
DEFAULT_MAX_SKIPPED_SAMPLES = 1_000

_NO_FOLLOW = getattr(os, "O_NOFOLLOW", 0)
_FILE_FLAGS = os.O_RDONLY | _NO_FOLLOW | getattr(os, "O_NONBLOCK", 0)
_DIRECTORY_FLAGS = os.O_RDONLY | _NO_FOLLOW | getattr(os, "O_DIRECTORY", 0)


@dataclass(frozen=True, slots=True)
class FileDiscoveryOptions:
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES
    max_files: int = DEFAULT_MAX_FILES
    max_skipped_samples: int = DEFAULT_MAX_SKIPPED_SAMPLES
    exclusions: ExclusionRules = field(default_factory=ExclusionRules)

    def __post_init__(self) -> None:
        if self.max_file_size_bytes < 0:
            raise ValueError("max_file_size_bytes must not be negative.")
        if self.max_files < 1:
            raise ValueError("max_files must be at least 1.")
        if self.max_skipped_samples < 0:
            raise ValueError("max_skipped_samples must not be negative.")


class _Kind(Enum):
    SYMLINK = auto()
    DIRECTORY = auto()
    FILE = auto()
    OTHER = auto()
    UNKNOWN = auto()


type _Listing = Iterator[tuple[str, _Kind]]


class FileDiscovery:
    """List the text files of a cloned repository that are worth analysing.

    Traversal never follows symbolic links: every directory and file is opened
    relative to its already-open parent with ``O_NOFOLLOW``, so no reported path
    can resolve outside the workspace, even if the tree changes during the walk.
    At most ``BINARY_SNIFF_BYTES`` of any file are read.
    """

    def __init__(
        self,
        options: FileDiscoveryOptions | None = None,
        *,
        language_detector: Callable[[str], Language | None] = detect_language,
    ) -> None:
        self._options = options or FileDiscoveryOptions()
        self._detect_language = language_detector

    def discover(self, workspace: RepositoryWorkspace) -> DiscoveryResult:
        collector = _Collector(self._options)
        root_fd = _open_root(workspace.path)
        stack: list[tuple[int, str, _Listing]] = []
        try:
            try:
                stack.append((root_fd, "", _list_directory(root_fd)))
            except OSError as exc:
                raise FileDiscoveryError() from exc
            while stack and not collector.truncated:
                dir_fd, prefix, listing = stack[-1]
                item = next(listing, None)
                if item is None:
                    stack.pop()
                    if dir_fd != root_fd:
                        os.close(dir_fd)
                    continue
                name, kind = item
                child = self._visit(dir_fd, prefix + name, name, kind, collector)
                if child is not None:
                    stack.append(child)
        finally:
            for dir_fd, _, _ in stack:
                if dir_fd != root_fd:
                    os.close(dir_fd)
            os.close(root_fd)
        return collector.result()

    def _visit(
        self, dir_fd: int, path: str, name: str, kind: _Kind, collector: "_Collector"
    ) -> tuple[int, str, _Listing] | None:
        match kind:
            case _Kind.SYMLINK:
                collector.skip(path, SkipReason.SYMLINK)
            case _Kind.DIRECTORY:
                if self._options.exclusions.excludes_directory(name):
                    collector.skip(path, SkipReason.EXCLUDED_DIRECTORY)
                else:
                    return self._enter_directory(dir_fd, path, name, collector)
            case _Kind.FILE:
                self._inspect_file(dir_fd, path, name, collector)
            case _Kind.OTHER:
                collector.skip(path, SkipReason.NOT_REGULAR_FILE)
            case _Kind.UNKNOWN:
                collector.skip(path, SkipReason.UNREADABLE)
        return None

    def _enter_directory(
        self, dir_fd: int, path: str, name: str, collector: "_Collector"
    ) -> tuple[int, str, _Listing] | None:
        try:
            child_fd = os.open(name, _DIRECTORY_FLAGS, dir_fd=dir_fd)
        except OSError as exc:
            collector.skip(path, _open_failure_reason(exc))
            return None
        try:
            listing = _list_directory(child_fd)
        except OSError:
            os.close(child_fd)
            collector.skip(path, SkipReason.UNREADABLE)
            return None
        return child_fd, f"{path}/", listing

    def _inspect_file(
        self, dir_fd: int, path: str, name: str, collector: "_Collector"
    ) -> None:
        try:
            fd = os.open(name, _FILE_FLAGS, dir_fd=dir_fd)
        except OSError as exc:
            collector.skip(path, _open_failure_reason(exc))
            return
        try:
            status = os.fstat(fd)
            if not stat.S_ISREG(status.st_mode):
                collector.skip(path, SkipReason.NOT_REGULAR_FILE)
                return
            if status.st_size > self._options.max_file_size_bytes:
                collector.skip(path, SkipReason.TOO_LARGE)
                return
            if looks_binary(os.read(fd, BINARY_SNIFF_BYTES)):
                collector.skip(path, SkipReason.BINARY)
                return
        except OSError:
            collector.skip(path, SkipReason.UNREADABLE)
            return
        finally:
            os.close(fd)
        collector.add(
            DiscoveredFile(
                path=path,
                size_bytes=status.st_size,
                extension=file_extension(path),
                language=self._detect_language(path),
            )
        )


class _Collector:
    def __init__(self, options: FileDiscoveryOptions) -> None:
        self._options = options
        self._files: list[DiscoveredFile] = []
        self._skipped: list[SkippedPath] = []
        self._skipped_counts: Counter[SkipReason] = Counter()
        self.truncated = False

    def add(self, file: DiscoveredFile) -> None:
        if len(self._files) >= self._options.max_files:
            self.truncated = True
            return
        self._files.append(file)

    def skip(self, path: str, reason: SkipReason) -> None:
        self._skipped_counts[reason] += 1
        if len(self._skipped) < self._options.max_skipped_samples:
            self._skipped.append(SkippedPath(path=path, reason=reason))

    def result(self) -> DiscoveryResult:
        return DiscoveryResult(
            files=tuple(sorted(self._files, key=lambda file: file.path)),
            skipped=tuple(self._skipped),
            skipped_counts=MappingProxyType(dict(sorted(self._skipped_counts.items()))),
            truncated=self.truncated,
        )


def _open_root(root: Path) -> int:
    try:
        return os.open(root, _DIRECTORY_FLAGS)
    except OSError as exc:
        raise FileDiscoveryError() from exc


def _list_directory(dir_fd: int) -> _Listing:
    # Entry types must be read while the listing is open: when the filesystem
    # does not report them, DirEntry falls back to a stat through its own handle.
    with os.scandir(dir_fd) as entries:
        listing = sorted((entry.name, _kind(entry)) for entry in entries)
    return iter(listing)


def _kind(entry: os.DirEntry[str]) -> _Kind:
    try:
        if entry.is_symlink():
            return _Kind.SYMLINK
        if entry.is_dir(follow_symlinks=False):
            return _Kind.DIRECTORY
        if entry.is_file(follow_symlinks=False):
            return _Kind.FILE
    except OSError:
        return _Kind.UNKNOWN
    return _Kind.OTHER


def _open_failure_reason(exc: OSError) -> SkipReason:
    # O_NOFOLLOW reports a symlink swapped in after listing as ELOOP, and
    # O_DIRECTORY reports a former directory replaced by a file as ENOTDIR.
    if exc.errno in (errno.ELOOP, errno.ENOTDIR):
        return SkipReason.SYMLINK
    return SkipReason.UNREADABLE
