from collections.abc import Iterator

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
from tree_sitter import Node

from bugle.modules.code_intelligence.application import (
    ParsedFile,
    ParserInitializationError,
    ParsingError,
    SourcePosition,
    SyntaxDiagnosticKind,
    UnsupportedLanguageError,
)
from bugle.modules.code_intelligence.domain import (
    DiscoveredFile,
    Language,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    MAX_DIAGNOSTICS,
    PYTHON_GRAMMAR,
    TSX_GRAMMAR,
    TYPESCRIPT_GRAMMAR,
    Grammar,
    GrammarRegistry,
    TreeSitterParser,
    default_grammar_registry,
)
from bugle.modules.code_intelligence.infrastructure import (
    tree_sitter_parser as tree_sitter_parser_module,
)


def discovered(path: str, language: Language | None = None) -> DiscoveredFile:
    return DiscoveredFile(
        path=path,
        size_bytes=0,
        extension=file_extension(path),
        language=language or detect_language(path),
    )


@pytest.fixture(scope="module")
def parser() -> TreeSitterParser:
    return TreeSitterParser()


def parse(parser: TreeSitterParser, path: str, source: str) -> ParsedFile:
    return parser.parse(discovered(path), source.encode())


def walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.children:
        yield from walk(child)


def names_of(parsed: ParsedFile, node_type: str) -> list[str]:
    return [
        name.text.decode()
        for node in walk(parsed.root_node)
        if node.type == node_type and (name := node.child_by_field_name("name"))
    ]


class TestPython:
    def test_valid_source_with_nested_classes_and_functions(
        self, parser: TreeSitterParser
    ) -> None:
        parsed = parse(parser, "payments/models.py", PYTHON_SOURCE)

        assert parsed.path == "payments/models.py"
        assert parsed.language is Language.PYTHON
        assert parsed.grammar_name == "python"
        assert parsed.source == PYTHON_SOURCE.encode()
        assert parsed.root_node.type == "module"
        assert parsed.has_syntax_errors is False
        assert parsed.diagnostics == ()
        assert names_of(parsed, "class_definition") == ["Payment", "Status"]
        assert names_of(parsed, "function_definition") == [
            "label",
            "make_processor",
            "apply",
            "round_up",
            "settle",
        ]

    def test_syntax_errors_keep_the_partial_tree(
        self, parser: TreeSitterParser
    ) -> None:
        parsed = parse(parser, "broken.py", PYTHON_WITH_ERRORS)

        assert parsed.has_syntax_errors is True
        assert names_of(parsed, "function_definition") == ["broken", "still_parsed"]
        kinds = [(d.kind, d.node_type) for d in parsed.diagnostics]
        assert kinds == [
            (SyntaxDiagnosticKind.MISSING, ")"),
            (SyntaxDiagnosticKind.ERROR, "ERROR"),
        ]
        missing, error = parsed.diagnostics
        assert missing.start == missing.end == SourcePosition(line=0, column=11)
        assert error.start.line == 5
        assert b"[value, 2" in parsed.source[error.start_byte : error.end_byte]

    def test_empty_file(self, parser: TreeSitterParser) -> None:
        parsed = parse(parser, "pkg/__init__.py", "")

        assert parsed.source == b""
        assert parsed.root_node.type == "module"
        assert parsed.root_node.child_count == 0
        assert parsed.has_syntax_errors is False

    def test_unicode_identifiers_and_strings(self, parser: TreeSitterParser) -> None:
        parsed = parse(parser, "i18n.py", PYTHON_UNICODE)

        assert parsed.has_syntax_errors is False
        assert names_of(parsed, "function_definition") == ["grüße"]
        identifiers = {
            node.text.decode()
            for node in walk(parsed.root_node)
            if node.type == "identifier"
        }
        assert {"café", "名前"} <= identifiers
        strings = [
            n.text.decode() for n in walk(parsed.root_node) if n.type == "string"
        ]
        assert strings[0] == '"naïve ✓ 😀"'

    def test_diagnostic_columns_count_bytes(self, parser: TreeSitterParser) -> None:
        prefix = "def grüße("
        parsed = parse(parser, "i18n.py", f"{prefix}:\n    pass\n")

        (missing,) = parsed.diagnostics
        assert missing.kind is SyntaxDiagnosticKind.MISSING
        assert missing.start == SourcePosition(line=0, column=len(prefix.encode()))
        assert missing.start.column != len(prefix)

    def test_large_file_within_discovery_limit(self, parser: TreeSitterParser) -> None:
        source = "".join(
            f"def function_{i}(value):\n    return value + {i}\n\n"
            for i in range(20_000)
        )
        assert len(source.encode()) < 1024 * 1024

        parsed = parse(parser, "generated.py", source)

        assert parsed.has_syntax_errors is False
        assert parsed.root_node.named_child_count == 20_000

    def test_diagnostics_are_capped(self, parser: TreeSitterParser) -> None:
        source = "".join(f"def f{i}(:\n    pass\n" for i in range(MAX_DIAGNOSTICS + 50))

        parsed = parse(parser, "noisy.py", source)

        assert parsed.has_syntax_errors is True
        assert len(parsed.diagnostics) == MAX_DIAGNOSTICS


class TestJavaScriptAndTypeScript:
    @pytest.mark.parametrize(
        ("path", "source", "grammar_name"),
        [
            ("web/cart.js", JAVASCRIPT_SOURCE, "javascript"),
            ("web/cart.mjs", JAVASCRIPT_SOURCE, "javascript"),
            ("web/CartView.jsx", JSX_SOURCE, "javascript"),
            ("web/CartView.js", JSX_SOURCE, "javascript"),
            ("src/repository.ts", TYPESCRIPT_SOURCE, "typescript"),
            ("src/repository.mts", TYPESCRIPT_SOURCE, "typescript"),
            ("src/repository.cts", TYPESCRIPT_SOURCE, "typescript"),
            ("src/Badge.tsx", TSX_SOURCE, "tsx"),
            ("src/BADGE.TSX", TSX_SOURCE, "tsx"),
        ],
    )
    def test_valid_sources_parse_with_the_right_grammar(
        self, parser: TreeSitterParser, path: str, source: str, grammar_name: str
    ) -> None:
        parsed = parse(parser, path, source)

        assert parsed.grammar_name == grammar_name
        assert parsed.has_syntax_errors is False
        assert parsed.diagnostics == ()
        assert parsed.root_node.type == "program"

    def test_javascript_and_typescript_are_distinct_languages(
        self, parser: TreeSitterParser
    ) -> None:
        assert (
            parse(parser, "cart.js", JAVASCRIPT_SOURCE).language is Language.JAVASCRIPT
        )
        assert (
            parse(parser, "repo.ts", TYPESCRIPT_SOURCE).language is Language.TYPESCRIPT
        )

    def test_typescript_is_not_parsed_with_the_javascript_grammar(
        self, parser: TreeSitterParser
    ) -> None:
        as_typescript = parser.parse(discovered("repo.ts"), TYPESCRIPT_SOURCE.encode())
        as_javascript = parser.parse(
            discovered("repo.ts", Language.JAVASCRIPT), TYPESCRIPT_SOURCE.encode()
        )

        assert as_typescript.has_syntax_errors is False
        assert as_javascript.grammar_name == "javascript"
        assert as_javascript.has_syntax_errors is True
        interface = next(
            n
            for n in walk(as_typescript.root_node)
            if n.type == "interface_declaration"
        )
        assert interface.child_by_field_name("name").text == b"Repository"

    def test_tsx_and_ts_grammars_are_chosen_by_extension(
        self, parser: TreeSitterParser
    ) -> None:
        jsx_in_ts = parse(parser, "Badge.ts", TSX_SOURCE)
        assertion_in_tsx = parse(parser, "legacy.tsx", "const value = <string>input;\n")

        assert jsx_in_ts.grammar_name == "typescript"
        assert jsx_in_ts.has_syntax_errors is True
        assert assertion_in_tsx.grammar_name == "tsx"
        assert assertion_in_tsx.has_syntax_errors is True

    def test_javascript_syntax_error_keeps_partial_tree(
        self, parser: TreeSitterParser
    ) -> None:
        source = "function ok() { return 1; }\nfunction broken( {\n"

        parsed = parse(parser, "broken.js", source)

        assert parsed.has_syntax_errors is True
        assert parsed.diagnostics
        assert names_of(parsed, "function_declaration")[0] == "ok"


class TestRegistryAndUnsupportedLanguages:
    @pytest.mark.parametrize(
        "file",
        [
            discovered("README.md"),
            discovered("main.go"),
            discovered("Makefile"),
            discovered("native/lib.h"),
        ],
    )
    def test_unsupported_files_are_rejected_explicitly(
        self, parser: TreeSitterParser, file: DiscoveredFile
    ) -> None:
        assert parser.supports(file) is False

        with pytest.raises(UnsupportedLanguageError) as exc_info:
            parser.parse(file, b"anything")

        assert exc_info.value.language is file.language

    def test_default_registry_resolution(self) -> None:
        registry = default_grammar_registry()

        assert registry.resolve(Language.TYPESCRIPT, ".ts") is TYPESCRIPT_GRAMMAR
        assert registry.resolve(Language.TYPESCRIPT, ".tsx") is TSX_GRAMMAR
        assert registry.resolve(Language.TYPESCRIPT, None) is TYPESCRIPT_GRAMMAR
        assert registry.resolve(Language.PYTHON, ".pyi") is PYTHON_GRAMMAR
        assert registry.resolve(Language.GO, ".go") is None
        assert registry.resolve(None, ".py") is None

    def test_registry_is_extensible(self) -> None:
        registry = default_grammar_registry()
        registry.register(
            Language.JSON, Grammar(name="json", module="tree_sitter_json")
        )

        assert registry.resolve(Language.JSON, ".json") == Grammar(
            name="json", module="tree_sitter_json"
        )

    def test_extension_specific_registration_does_not_set_a_default(self) -> None:
        registry = GrammarRegistry()
        registry.register(Language.TYPESCRIPT, TSX_GRAMMAR, extensions=[".TSX"])

        assert registry.resolve(Language.TYPESCRIPT, ".tsx") is TSX_GRAMMAR
        assert registry.resolve(Language.TYPESCRIPT, ".ts") is None


class TestParserFailures:
    @pytest.mark.parametrize(
        ("grammar", "cause"),
        [
            (Grammar(name="python", module="bugle_missing_grammar"), ImportError),
            (
                Grammar(name="python", module="tree_sitter_python", function="nope"),
                AttributeError,
            ),
            (Grammar(name="python", module="builtins", function="object"), TypeError),
        ],
        ids=["missing-package", "missing-function", "invalid-language"],
    )
    def test_initialization_failure(
        self, grammar: Grammar, cause: type[Exception]
    ) -> None:
        registry = GrammarRegistry()
        registry.register(Language.PYTHON, grammar)
        parser = TreeSitterParser(registry)

        assert parser.supports(discovered("app.py")) is True
        with pytest.raises(ParserInitializationError) as exc_info:
            parser.parse(discovered("app.py"), b"x = 1\n")

        assert str(exc_info.value) == "The python parser could not be initialised."
        assert isinstance(exc_info.value.__cause__, cause)

    def test_missing_tree_is_a_parsing_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class CancelledParser:
            def __init__(self, language: object) -> None:
                self.language = language

            def parse(self, source: bytes) -> None:
                return None

        monkeypatch.setattr(tree_sitter_parser_module, "Parser", CancelledParser)

        with pytest.raises(ParsingError, match="did not produce a syntax tree"):
            TreeSitterParser().parse(discovered("app.py"), b"x = 1\n")

    def test_parsers_are_reused_per_grammar(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        created: list[object] = []
        real_parser = tree_sitter_parser_module.Parser

        def counting_parser(language: object) -> object:
            created.append(language)
            return real_parser(language)

        monkeypatch.setattr(tree_sitter_parser_module, "Parser", counting_parser)
        parser = TreeSitterParser()

        for path in ("a.py", "b.py", "c.ts", "d.ts", "e.tsx"):
            parser.parse(discovered(path), b"")

        assert len(created) == 3
