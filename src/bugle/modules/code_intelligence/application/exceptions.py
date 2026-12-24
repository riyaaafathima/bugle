from uuid import UUID

from bugle.modules.code_intelligence.domain import Language


class CodeIntelligenceError(Exception):
    """Base error for code intelligence logic."""


class GraphSnapshotExistsError(CodeIntelligenceError):
    """Raised when an analysis job already has a persisted graph snapshot."""

    def __init__(self, analysis_job_id: UUID) -> None:
        self.analysis_job_id = analysis_job_id
        super().__init__(
            f"A code graph snapshot already exists for analysis job {analysis_job_id}."
        )


class UnsupportedGraphFormatError(CodeIntelligenceError):
    """Raised when a stored graph uses a format version this release cannot load."""

    def __init__(self, format_version: int) -> None:
        self.format_version = format_version
        super().__init__(f"Graph format version {format_version} is not supported.")


class CorruptCodeGraphError(CodeIntelligenceError):
    """Raised when persisted graph data cannot be reconstructed into a valid graph."""

    def __init__(self, graph_id: UUID) -> None:
        self.graph_id = graph_id
        super().__init__(f"Stored code graph {graph_id} is corrupt.")


class FileDiscoveryError(CodeIntelligenceError):
    """Raised when the repository root itself cannot be inspected."""

    def __init__(self) -> None:
        super().__init__("The repository workspace is not a readable directory.")


class SourceParsingError(CodeIntelligenceError):
    """Base error for a source file that could not be parsed.

    Messages are safe to show to users; the underlying cause is chained.
    """


class UnsupportedLanguageError(SourceParsingError):
    def __init__(self, language: Language | None) -> None:
        self.language = language
        super().__init__(f"No parser is available for {language or 'unknown'} files.")


class SourceReadError(SourceParsingError):
    def __init__(self) -> None:
        super().__init__("The source file could not be read safely.")


class ParserInitializationError(SourceParsingError):
    def __init__(self, grammar_name: str) -> None:
        self.grammar_name = grammar_name
        super().__init__(f"The {grammar_name} parser could not be initialised.")


class ParsingError(SourceParsingError):
    def __init__(self, grammar_name: str) -> None:
        self.grammar_name = grammar_name
        super().__init__(f"The {grammar_name} parser did not produce a syntax tree.")
