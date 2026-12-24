from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from bugle.modules.code_intelligence.domain.languages import Language


class SkipReason(StrEnum):
    EXCLUDED_DIRECTORY = "excluded_directory"
    SYMLINK = "symlink"
    NOT_REGULAR_FILE = "not_regular_file"
    TOO_LARGE = "too_large"
    BINARY = "binary"
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class DiscoveredFile:
    """A source candidate. ``path`` is POSIX-style and relative to the repository."""

    path: str
    size_bytes: int
    extension: str | None
    language: Language | None


@dataclass(frozen=True, slots=True)
class SkippedPath:
    path: str
    reason: SkipReason


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    """Files are sorted by path. ``skipped`` may be a capped sample, but
    ``skipped_counts`` always counts every skipped entry. ``truncated`` means the
    file limit was reached and the repository was not fully inspected.
    """

    files: tuple[DiscoveredFile, ...]
    skipped: tuple[SkippedPath, ...]
    skipped_counts: Mapping[SkipReason, int]
    truncated: bool

    @property
    def total_files(self) -> int:
        return len(self.files)

    @property
    def total_bytes(self) -> int:
        return sum(file.size_bytes for file in self.files)

    @property
    def language_counts(self) -> Mapping[Language, int]:
        """Files per detected language, excluding files of unknown language."""
        return _frozen_counts(f.language for f in self.files if f.language is not None)

    @property
    def unknown_language_count(self) -> int:
        return sum(1 for file in self.files if file.language is None)


def _frozen_counts[K](items: Iterable[K]) -> Mapping[K, int]:
    return MappingProxyType(dict(sorted(Counter(items).items())))
