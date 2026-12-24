import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest
from source_fixtures import JAVASCRIPT_SOURCE, PYTHON_SOURCE, TYPESCRIPT_SOURCE

from bugle.modules.code_intelligence.application import (
    ExtractSymbols,
    FileDiscovery,
    FileSymbols,
    ParsedFile,
    ParseFiles,
    ParseResult,
    SymbolExtractionFailure,
)
from bugle.modules.code_intelligence.domain import Language, SymbolKind
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_symbol_extractors,
)
from bugle.modules.repository.infrastructure import (
    TemporaryRepositoryWorkspace,
    TemporaryWorkspaceFactory,
)

REPOSITORY_FILES = {
    "web/repository.ts": TYPESCRIPT_SOURCE,
    "api/payments.py": PYTHON_SOURCE,
    "web/cart.js": JAVASCRIPT_SOURCE,
    "README.md": "# Shop\n",
}


@pytest.fixture
def repository(tmp_path: Path) -> Iterator[TemporaryRepositoryWorkspace]:
    with TemporaryWorkspaceFactory(root=tmp_path / "workspaces").create() as created:
        for relative, content in REPOSITORY_FILES.items():
            path = created.path / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        yield created


def parse_repository(repository: TemporaryRepositoryWorkspace) -> ParseResult:
    discovery = FileDiscovery().discover(repository)
    return ParseFiles(TreeSitterParser()).parse(repository, discovery)


class RecordingExtractor:
    def __init__(self) -> None:
        self.paths: list[str] = []

    def extract(self, parsed: ParsedFile) -> FileSymbols:
        self.paths.append(parsed.path)
        return FileSymbols(
            path=parsed.path, language=parsed.language, symbols=(), diagnostics=()
        )


class TestExtractSymbols:
    def test_extracts_every_parsed_file_in_path_order(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = ExtractSymbols(default_symbol_extractors()).extract(
            parse_repository(repository)
        )

        assert [file.path for file in result.files] == [
            "api/payments.py",
            "web/cart.js",
            "web/repository.ts",
        ]
        assert result.failures == ()
        modules = [file.symbols[0] for file in result.files]
        assert [(m.kind, m.qualified_name) for m in modules] == [
            (SymbolKind.MODULE, "api.payments"),
            (SymbolKind.MODULE, "web/cart"),
            (SymbolKind.MODULE, "web/repository"),
        ]

    def test_files_without_an_extractor_are_reported_and_others_still_extracted(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        recording = RecordingExtractor()
        extract_symbols = ExtractSymbols({Language.PYTHON: recording})

        result = extract_symbols.extract(parse_repository(repository))

        assert recording.paths == ["api/payments.py"]
        assert [file.path for file in result.files] == ["api/payments.py"]
        assert result.failures == (
            SymbolExtractionFailure(
                path="web/cart.js",
                language=Language.JAVASCRIPT,
                message="No symbol extractor is available for javascript files.",
            ),
            SymbolExtractionFailure(
                path="web/repository.ts",
                language=Language.TYPESCRIPT,
                message="No symbol extractor is available for typescript files.",
            ),
        )

    def test_languages_outside_the_default_registry_are_unsupported(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        parsed = parse_repository(repository).parsed[0]
        go_file = dataclasses.replace(parsed, path="cmd/main.go", language=Language.GO)

        result = ExtractSymbols(default_symbol_extractors()).extract(
            ParseResult(parsed=(go_file,), failures=())
        )

        assert result.files == ()
        assert [(f.path, f.language) for f in result.failures] == [
            ("cmd/main.go", Language.GO)
        ]

    def test_unsorted_parse_results_produce_sorted_output(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        parse_result = parse_repository(repository)
        shuffled = ParseResult(parsed=tuple(reversed(parse_result.parsed)), failures=())
        extract_symbols = ExtractSymbols(default_symbol_extractors())

        assert extract_symbols.extract(shuffled) == extract_symbols.extract(
            parse_result
        )
