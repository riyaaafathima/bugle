from bugle.modules.code_intelligence.domain import Language


class CodeIntelligenceError(Exception):
    """Base error for code intelligence logic."""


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
