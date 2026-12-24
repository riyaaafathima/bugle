import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from source_fixtures import (
    JAVASCRIPT_SOURCE,
    JSX_SOURCE,
    PYTHON_SOURCE,
    PYTHON_UNICODE,
    PYTHON_WITH_ERRORS,
    TSX_SOURCE,
    TYPESCRIPT_SOURCE,
)

from bugle.modules.code_intelligence.application import (
    FileDiscovery,
    ParsedFile,
    ParseFailure,
    ParseFailureReason,
    ParseFiles,
    ParsingError,
    SourceReadError,
)
from bugle.modules.code_intelligence.application.workspace_files import (
    read_workspace_file,
)
from bugle.modules.code_intelligence.domain import (
    DiscoveredFile,
    DiscoveryResult,
    Language,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    Grammar,
    GrammarRegistry,
    TreeSitterParser,
    default_grammar_registry,
)
from bugle.modules.repository.infrastructure import (
    TemporaryRepositoryWorkspace,
    TemporaryWorkspaceFactory,
)

REPOSITORY_FILES = {
    "README.md": "# Shop\n",
    "Makefile": "test:\n\tpytest\n",
    "api/payments.py": PYTHON_SOURCE,
    "api/broken.py": PYTHON_WITH_ERRORS,
    "api/i18n.py": PYTHON_UNICODE,
    "api/__init__.py": "",
    "web/cart.js": JAVASCRIPT_SOURCE,
    "web/CartView.jsx": JSX_SOURCE,
    "web/repository.ts": TYPESCRIPT_SOURCE,
    "web/Badge.tsx": TSX_SOURCE,
    "cmd/main.go": "package main\n",
}


def write_files(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def discovered(path: str, size_bytes: int = 0) -> DiscoveredFile:
    return DiscoveredFile(
        path=path,
        size_bytes=size_bytes,
        extension=file_extension(path),
        language=detect_language(path),
    )


def discovery_of(*files: DiscoveredFile) -> DiscoveryResult:
    return DiscoveryResult(files=files, skipped=(), skipped_counts={}, truncated=False)


@pytest.fixture
def workspace(tmp_path: Path) -> Iterator[TemporaryRepositoryWorkspace]:
    with TemporaryWorkspaceFactory(root=tmp_path / "workspaces").create() as created:
        yield created


@pytest.fixture
def repository(workspace: TemporaryRepositoryWorkspace) -> TemporaryRepositoryWorkspace:
    write_files(workspace.path, REPOSITORY_FILES)
    return workspace


def failure_reasons(
    failures: tuple[ParseFailure, ...],
) -> dict[str, ParseFailureReason]:
    return {failure.path: failure.reason for failure in failures}


class TestDiscoveryToSyntaxTrees:
    def test_parses_every_supported_file_from_discovery(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        discovery = FileDiscovery().discover(repository)

        result = ParseFiles(TreeSitterParser()).parse(repository, discovery)

        grammars = {parsed.path: parsed.grammar_name for parsed in result.parsed}
        assert grammars == {
            "api/__init__.py": "python",
            "api/broken.py": "python",
            "api/i18n.py": "python",
            "api/payments.py": "python",
            "web/Badge.tsx": "tsx",
            "web/CartView.jsx": "javascript",
            "web/cart.js": "javascript",
            "web/repository.ts": "typescript",
        }
        assert failure_reasons(result.failures) == {
            "Makefile": ParseFailureReason.UNSUPPORTED_LANGUAGE,
            "README.md": ParseFailureReason.UNSUPPORTED_LANGUAGE,
            "cmd/main.go": ParseFailureReason.UNSUPPORTED_LANGUAGE,
        }
        go_failure = next(f for f in result.failures if f.path == "cmd/main.go")
        assert go_failure.language is Language.GO
        assert go_failure.message == "No parser is available for go files."

    def test_source_bytes_and_syntax_errors_are_preserved(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = ParseFiles(TreeSitterParser()).parse(
            repository, FileDiscovery().discover(repository)
        )

        by_path = {parsed.path: parsed for parsed in result.parsed}
        for path, parsed in by_path.items():
            assert parsed.source == REPOSITORY_FILES[path].encode()
        assert [p.path for p in result.parsed if p.has_syntax_errors] == [
            "api/broken.py"
        ]
        assert by_path["api/broken.py"].diagnostics

    def test_results_are_sorted_and_deterministic(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        files = FileDiscovery().discover(repository).files
        shuffled = discovery_of(*reversed(files))
        use_case = ParseFiles(TreeSitterParser())

        first = use_case.parse(repository, shuffled)
        second = use_case.parse(repository, discovery_of(*files))

        def summary(parsed: tuple[ParsedFile, ...]) -> list[tuple[str, str, int]]:
            return [(p.path, str(p.root_node), len(p.diagnostics)) for p in parsed]

        assert [p.path for p in first.parsed] == sorted(p.path for p in first.parsed)
        assert [f.path for f in first.failures] == sorted(
            f.path for f in first.failures
        )
        assert summary(first.parsed) == summary(second.parsed)
        assert first.failures == second.failures

    def test_empty_discovery(self, workspace: TemporaryRepositoryWorkspace) -> None:
        result = ParseFiles(TreeSitterParser()).parse(workspace, discovery_of())

        assert result.parsed == ()
        assert result.failures == ()


class TestReadFailures:
    def test_file_removed_after_discovery(
        self, repository: TemporaryRepositoryWorkspace, tmp_path: Path
    ) -> None:
        discovery = FileDiscovery().discover(repository)
        (repository.path / "api" / "payments.py").unlink()

        result = ParseFiles(TreeSitterParser()).parse(repository, discovery)

        failure = next(f for f in result.failures if f.path == "api/payments.py")
        assert failure.reason is ParseFailureReason.READ_FAILED
        assert failure.message == "The source file could not be read safely."
        assert str(tmp_path) not in failure.message
        assert "api/broken.py" in [p.path for p in result.parsed]

    def test_file_replaced_by_symlink_after_discovery(
        self, repository: TemporaryRepositoryWorkspace, tmp_path: Path
    ) -> None:
        secret = tmp_path / "secret.py"
        secret.write_text("TOKEN = 'secret'\n", encoding="utf-8")
        discovery = FileDiscovery().discover(repository)
        target = repository.path / "api" / "payments.py"
        target.unlink()
        target.symlink_to(secret)

        result = ParseFiles(TreeSitterParser()).parse(repository, discovery)

        assert failure_reasons(result.failures)["api/payments.py"] is (
            ParseFailureReason.READ_FAILED
        )
        assert all(b"secret" not in parsed.source for parsed in result.parsed)

    def test_file_grown_past_the_size_limit(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        discovery = FileDiscovery().discover(repository)
        (repository.path / "api" / "i18n.py").write_text(
            "x = 1\n" * 100, encoding="utf-8"
        )

        result = ParseFiles(TreeSitterParser(), max_file_size_bytes=200).parse(
            repository, discovery
        )

        assert failure_reasons(result.failures)["api/i18n.py"] is (
            ParseFailureReason.READ_FAILED
        )

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0,
        reason="root ignores file permissions",
    )
    def test_unreadable_file(self, repository: TemporaryRepositoryWorkspace) -> None:
        discovery = FileDiscovery().discover(repository)
        (repository.path / "web" / "cart.js").chmod(0)

        result = ParseFiles(TreeSitterParser()).parse(repository, discovery)

        assert failure_reasons(result.failures)["web/cart.js"] is (
            ParseFailureReason.READ_FAILED
        )


class TestParserFailuresInBatch:
    def test_one_broken_grammar_does_not_stop_other_languages(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        registry = default_grammar_registry()
        registry.register(
            Language.PYTHON, Grammar(name="python", module="bugle_missing_grammar")
        )

        result = ParseFiles(TreeSitterParser(registry)).parse(
            repository, FileDiscovery().discover(repository)
        )

        reasons = failure_reasons(result.failures)
        python_files = [p for p in REPOSITORY_FILES if p.endswith(".py")]
        assert {reasons[path] for path in python_files} == {
            ParseFailureReason.PARSER_UNAVAILABLE
        }
        assert {p.grammar_name for p in result.parsed} == {
            "javascript",
            "typescript",
            "tsx",
        }

    def test_parse_failure_is_reported(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {"app.py": "x = 1\n"})

        class FailingParser:
            def supports(self, file: DiscoveredFile) -> bool:
                return True

            def parse(self, file: DiscoveredFile, source: bytes) -> ParsedFile:
                raise ParsingError("python")

        result = ParseFiles(FailingParser()).parse(
            workspace, discovery_of(discovered("app.py"))
        )

        assert result.failures == (
            ParseFailure(
                path="app.py",
                language=Language.PYTHON,
                reason=ParseFailureReason.PARSE_FAILED,
                message="The python parser did not produce a syntax tree.",
            ),
        )

    def test_unexpected_errors_are_not_swallowed(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {"app.py": "x = 1\n"})

        class BuggyParser:
            def supports(self, file: DiscoveredFile) -> bool:
                return True

            def parse(self, file: DiscoveredFile, source: bytes) -> ParsedFile:
                raise RuntimeError("bug")

        with pytest.raises(RuntimeError, match="bug"):
            ParseFiles(BuggyParser()).parse(
                workspace, discovery_of(discovered("app.py"))
            )

    def test_unsupported_files_are_never_read(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        result = ParseFiles(TreeSitterParser(GrammarRegistry())).parse(
            workspace, discovery_of(discovered("missing/on_disk.py"))
        )

        assert failure_reasons(result.failures) == {
            "missing/on_disk.py": ParseFailureReason.UNSUPPORTED_LANGUAGE
        }


class TestReadWorkspaceFile:
    def test_reads_exact_bytes(self, tmp_path: Path) -> None:
        content = b"\xef\xbb\xbfprint('hi')\r\nx = '\xc3\xa9'\r\n"
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "mod.py").write_bytes(content)

        assert read_workspace_file(tmp_path, "pkg/mod.py", max_bytes=1024) == content

    def test_reads_file_exactly_at_the_limit(self, tmp_path: Path) -> None:
        (tmp_path / "mod.py").write_bytes(b"x" * 10)

        assert read_workspace_file(tmp_path, "mod.py", max_bytes=10) == b"x" * 10
        with pytest.raises(SourceReadError):
            read_workspace_file(tmp_path, "mod.py", max_bytes=9)

    @pytest.mark.parametrize(
        "relative_path",
        ["../outside.py", "/etc/passwd", "pkg//mod.py", "./mod.py", "pkg/", ""],
    )
    def test_rejects_unsafe_paths(self, tmp_path: Path, relative_path: str) -> None:
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "mod.py").write_text("x\n", encoding="utf-8")
        (tmp_path / "mod.py").write_text("x\n", encoding="utf-8")

        with pytest.raises(SourceReadError):
            read_workspace_file(tmp_path, relative_path, max_bytes=1024)

    def test_does_not_follow_symlinked_directories(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.py").write_text("TOKEN = 1\n", encoding="utf-8")
        root = tmp_path / "root"
        root.mkdir()
        (root / "linked").symlink_to(outside, target_is_directory=True)

        with pytest.raises(SourceReadError):
            read_workspace_file(root, "linked/secret.py", max_bytes=1024)

    def test_rejects_non_regular_files(self, tmp_path: Path) -> None:
        os.mkfifo(tmp_path / "pipe.py")

        with pytest.raises(SourceReadError):
            read_workspace_file(tmp_path, "pipe.py", max_bytes=1024)
