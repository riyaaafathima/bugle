from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from bugle.modules.code_intelligence.application.parsing import ParsedFile
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    Language,
    SourcePosition,
)


@dataclass(frozen=True, slots=True)
class CallSite:
    """A call expression as written.

    ``name`` is the called name (``process`` in ``service.process()``) and
    ``receiver`` the expression before it, if any. ``name`` is None when the
    callee is not a name, e.g. ``handlers[0]()``. ``receiver_is_instance`` is
    True only when the receiver is provably the enclosing class's instance
    (``self`` as a method's first parameter, or ``this`` in a method).
    """

    callee: str
    name: str | None
    receiver: str | None
    receiver_is_instance: bool
    is_constructor_call: bool
    start: SourcePosition
    end: SourcePosition


@dataclass(frozen=True, slots=True)
class LocalBinding:
    """A name bound by a parameter, assignment or similar, not by a declaration."""

    name: str
    start: SourcePosition


@dataclass(frozen=True, slots=True)
class SourceReferences:
    calls: tuple[CallSite, ...]
    bindings: tuple[LocalBinding, ...]


class ReferenceExtractor(Protocol):
    def extract(self, parsed: ParsedFile) -> SourceReferences:
        """Collect call sites and local bindings, including from recoverable
        parts of a tree with syntax errors."""
        ...


class RelationshipDiagnosticKind(StrEnum):
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    """No reference extractor exists, so the file's calls were not extracted."""
    MISSING_SYMBOLS = "missing_symbols"
    """The file was parsed but has no symbols to attribute calls to."""


@dataclass(frozen=True, slots=True)
class RelationshipDiagnostic:
    kind: RelationshipDiagnosticKind
    path: str
    language: Language


@dataclass(frozen=True, slots=True)
class RelationshipExtractionResult:
    """Relationships grouped by path; within a file, containment, then imports,
    then calls, each in source order."""

    relationships: tuple[CodeRelationship, ...]
    diagnostics: tuple[RelationshipDiagnostic, ...]
