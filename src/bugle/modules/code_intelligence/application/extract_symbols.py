from collections.abc import Mapping

from bugle.modules.code_intelligence.application.parsing import ParseResult
from bugle.modules.code_intelligence.application.symbol_extraction import (
    FileSymbols,
    SymbolExtractionFailure,
    SymbolExtractionResult,
    SymbolExtractor,
)
from bugle.modules.code_intelligence.domain import Language


class ExtractSymbols:
    """Extract symbols from every parsed file using its language's extractor."""

    def __init__(self, extractors: Mapping[Language, SymbolExtractor]) -> None:
        self._extractors = dict(extractors)

    def extract(self, parse_result: ParseResult) -> SymbolExtractionResult:
        files: list[FileSymbols] = []
        failures: list[SymbolExtractionFailure] = []
        for parsed in sorted(parse_result.parsed, key=lambda parsed: parsed.path):
            extractor = self._extractors.get(parsed.language)
            if extractor is None:
                failures.append(
                    SymbolExtractionFailure(
                        path=parsed.path,
                        language=parsed.language,
                        message=(
                            f"No symbol extractor is available for "
                            f"{parsed.language} files."
                        ),
                    )
                )
                continue
            files.append(extractor.extract(parsed))
        return SymbolExtractionResult(files=tuple(files), failures=tuple(failures))
