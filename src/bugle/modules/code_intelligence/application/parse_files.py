import logging

from bugle.modules.code_intelligence.application.exceptions import (
    ParserInitializationError,
    ParsingError,
    SourceParsingError,
    SourceReadError,
    UnsupportedLanguageError,
)
from bugle.modules.code_intelligence.application.file_discovery import (
    DEFAULT_MAX_FILE_SIZE_BYTES,
)
from bugle.modules.code_intelligence.application.parsing import (
    ParsedFile,
    ParseFailure,
    ParseFailureReason,
    ParseResult,
    SourceParser,
)
from bugle.modules.code_intelligence.application.workspace_files import (
    read_workspace_file,
)
from bugle.modules.code_intelligence.domain import DiscoveredFile, DiscoveryResult
from bugle.modules.repository.application import RepositoryWorkspace

logger = logging.getLogger(__name__)

_FAILURE_REASONS: dict[type[SourceParsingError], ParseFailureReason] = {
    UnsupportedLanguageError: ParseFailureReason.UNSUPPORTED_LANGUAGE,
    SourceReadError: ParseFailureReason.READ_FAILED,
    ParserInitializationError: ParseFailureReason.PARSER_UNAVAILABLE,
    ParsingError: ParseFailureReason.PARSE_FAILED,
}


class ParseFiles:
    """Parse every discovered file that has a registered grammar.

    One file's failure never stops the batch; it is reported in
    ``ParseResult.failures``. Errors outside the parsing contract propagate.
    """

    def __init__(
        self,
        parser: SourceParser,
        *,
        max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    ) -> None:
        self._parser = parser
        self._max_file_size_bytes = max_file_size_bytes

    def parse(
        self, workspace: RepositoryWorkspace, discovery: DiscoveryResult
    ) -> ParseResult:
        parsed: list[ParsedFile] = []
        failures: list[ParseFailure] = []
        for file in sorted(discovery.files, key=lambda file: file.path):
            try:
                parsed.append(self._parse_file(workspace, file))
            except tuple(_FAILURE_REASONS) as exc:
                failures.append(_failure(file, exc))
        return ParseResult(parsed=tuple(parsed), failures=tuple(failures))

    def _parse_file(
        self, workspace: RepositoryWorkspace, file: DiscoveredFile
    ) -> ParsedFile:
        if not self._parser.supports(file):
            raise UnsupportedLanguageError(file.language)
        source = read_workspace_file(
            workspace.path, file.path, max_bytes=self._max_file_size_bytes
        )
        return self._parser.parse(file, source)


def _failure(file: DiscoveredFile, exc: SourceParsingError) -> ParseFailure:
    reason = next(
        reason
        for error_type, reason in _FAILURE_REASONS.items()
        if isinstance(exc, error_type)
    )
    if reason is not ParseFailureReason.UNSUPPORTED_LANGUAGE:
        logger.warning("Could not parse %s: %s", file.path, reason, exc_info=exc)
    return ParseFailure(
        path=file.path, language=file.language, reason=reason, message=str(exc)
    )
