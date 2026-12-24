from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from tree_sitter import Node, Tree

from bugle.modules.code_intelligence.domain import (
    DiscoveredFile,
    Language,
    SourcePosition,
)


class SyntaxDiagnosticKind(StrEnum):
    ERROR = "error"
    """Input the grammar could not fit into the tree."""
    MISSING = "missing"
    """A token the parser inserted to recover, e.g. a closing bracket."""


@dataclass(frozen=True, slots=True)
class SyntaxDiagnostic:
    kind: SyntaxDiagnosticKind
    node_type: str
    """``ERROR`` for errors; the expected token or rule for missing nodes."""
    start: SourcePosition
    end: SourcePosition
    start_byte: int
    end_byte: int


@dataclass(frozen=True, slots=True)
class ParsedFile:
    """A file's concrete syntax tree. Trees with syntax errors are kept: they are
    partial, with the damage confined to the nodes named in ``diagnostics``.
    """

    path: str
    language: Language
    grammar_name: str
    source: bytes
    tree: Tree
    diagnostics: tuple[SyntaxDiagnostic, ...]

    @property
    def root_node(self) -> Node:
        return self.tree.root_node

    @property
    def has_syntax_errors(self) -> bool:
        return self.tree.root_node.has_error


class ParseFailureReason(StrEnum):
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    READ_FAILED = "read_failed"
    PARSER_UNAVAILABLE = "parser_unavailable"
    PARSE_FAILED = "parse_failed"


@dataclass(frozen=True, slots=True)
class ParseFailure:
    path: str
    language: Language | None
    reason: ParseFailureReason
    message: str


@dataclass(frozen=True, slots=True)
class ParseResult:
    """Both collections are sorted by path."""

    parsed: tuple[ParsedFile, ...]
    failures: tuple[ParseFailure, ...]


class SourceParser(Protocol):
    def supports(self, file: DiscoveredFile) -> bool:
        """Whether a grammar is registered for the file's language and extension."""
        ...

    def parse(self, file: DiscoveredFile, source: bytes) -> ParsedFile:
        """Parse ``source`` as the file's language.

        Raises ``UnsupportedLanguageError``, ``ParserInitializationError`` or
        ``ParsingError``. Syntax errors in the source are not exceptions; they
        are reported in ``ParsedFile.diagnostics``.
        """
        ...
