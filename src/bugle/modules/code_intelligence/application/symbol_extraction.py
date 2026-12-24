from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from bugle.modules.code_intelligence.application.parsing import ParsedFile
from bugle.modules.code_intelligence.domain import Language, SourcePosition, Symbol


class ExtractionDiagnosticKind(StrEnum):
    UNNAMED_DECLARATION = "unnamed_declaration"
    """A declaration whose name is absent or was inserted by error recovery."""


@dataclass(frozen=True, slots=True)
class ExtractionDiagnostic:
    """A declaration that could not become a symbol. Independent of the parser's
    syntax diagnostics, which remain on ``ParsedFile``.
    """

    kind: ExtractionDiagnosticKind
    node_type: str
    start: SourcePosition


@dataclass(frozen=True, slots=True)
class FileSymbols:
    """Symbols in source order; the file's module symbol is first."""

    path: str
    language: Language
    symbols: tuple[Symbol, ...]
    diagnostics: tuple[ExtractionDiagnostic, ...]


@dataclass(frozen=True, slots=True)
class SymbolExtractionFailure:
    path: str
    language: Language
    message: str


@dataclass(frozen=True, slots=True)
class SymbolExtractionResult:
    """Both collections are sorted by path."""

    files: tuple[FileSymbols, ...]
    failures: tuple[SymbolExtractionFailure, ...]


class SymbolExtractor(Protocol):
    def extract(self, parsed: ParsedFile) -> FileSymbols:
        """Extract symbols, including from the recoverable parts of a tree with
        syntax errors."""
        ...
