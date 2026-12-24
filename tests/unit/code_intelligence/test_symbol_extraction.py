import dataclasses
import sys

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
from tree_sitter import Node, Tree

from bugle.modules.code_intelligence.application import (
    ExtractionDiagnosticKind,
    FileSymbols,
    ParsedFile,
)
from bugle.modules.code_intelligence.domain import (
    DiscoveredFile,
    SourcePosition,
    Symbol,
    SymbolKind,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    EcmaScriptSymbolRules,
    PythonSymbolRules,
    TreeSitterParser,
    default_symbol_extractors,
)

PARSER = TreeSitterParser()
EXTRACTORS = default_symbol_extractors()


def parse(path: str, source: str) -> ParsedFile:
    file = DiscoveredFile(
        path=path,
        size_bytes=len(source.encode()),
        extension=file_extension(path),
        language=detect_language(path),
    )
    return PARSER.parse(file, source.encode())


def extract(path: str, source: str) -> FileSymbols:
    parsed = parse(path, source)
    return EXTRACTORS[parsed.language].extract(parsed)


def outline(result: FileSymbols) -> list[tuple[SymbolKind, str]]:
    return [(symbol.kind, symbol.qualified_name) for symbol in result.symbols]


def symbol_named(result: FileSymbols, qualified_name: str) -> Symbol:
    matches = [s for s in result.symbols if s.qualified_name == qualified_name]
    assert len(matches) == 1, matches
    return matches[0]


def span(symbol: Symbol) -> tuple[tuple[int, int], tuple[int, int]]:
    return (
        (symbol.start.line, symbol.start.column),
        (symbol.end.line, symbol.end.column),
    )


def imports(result: FileSymbols) -> list[tuple[str, str | None, str | None]]:
    return [
        (symbol.name, symbol.import_source, symbol.imported_name)
        for symbol in result.symbols
        if symbol.kind is SymbolKind.IMPORT
    ]


class TestPythonSymbols:
    def test_extracts_classes_functions_methods_and_imports_in_source_order(
        self,
    ) -> None:
        result = extract("api/payments.py", PYTHON_SOURCE)

        assert outline(result) == [
            (SymbolKind.MODULE, "api.payments"),
            (SymbolKind.IMPORT, "api.payments.dataclass"),
            (SymbolKind.CLASS, "api.payments.Payment"),
            (SymbolKind.CLASS, "api.payments.Payment.Status"),
            (SymbolKind.METHOD, "api.payments.Payment.Status.label"),
            (SymbolKind.FUNCTION, "api.payments.make_processor"),
            (SymbolKind.FUNCTION, "api.payments.make_processor.apply"),
            (SymbolKind.FUNCTION, "api.payments.make_processor.apply.round_up"),
            (SymbolKind.FUNCTION, "api.payments.settle"),
        ]
        assert result.diagnostics == ()

    def test_nested_functions_are_functions_parented_by_their_enclosing_function(
        self,
    ) -> None:
        result = extract("api/payments.py", PYTHON_SOURCE)

        processor = symbol_named(result, "api.payments.make_processor")
        apply = symbol_named(result, "api.payments.make_processor.apply")
        round_up = symbol_named(result, "api.payments.make_processor.apply.round_up")
        assert apply.parent_id == processor.id
        assert round_up.parent_id == apply.id
        assert round_up.name == "round_up"

    def test_async_functions_and_decorators(self) -> None:
        source = (
            "import functools\n"
            "\n"
            "@functools.lru_cache(maxsize=2)\n"
            "@final\n"
            "class Service:\n"
            "    @staticmethod\n"
            "    async def fetch():\n"
            "        pass\n"
            "\n"
            "    def close(self):\n"
            "        pass\n"
        )
        result = extract("svc.py", source)

        service = symbol_named(result, "svc.Service")
        fetch = symbol_named(result, "svc.Service.fetch")
        close = symbol_named(result, "svc.Service.close")
        assert service.decorators == ("functools.lru_cache(maxsize=2)", "final")
        assert span(service) == ((2, 0), (10, 12))
        assert (fetch.kind, fetch.is_async, fetch.decorators) == (
            SymbolKind.METHOD,
            True,
            ("staticmethod",),
        )
        assert span(fetch) == ((5, 4), (7, 12))
        assert (close.is_async, close.decorators) == (False, ())
        assert symbol_named(extract("p.py", PYTHON_SOURCE), "p.settle").is_async

    def test_import_forms(self) -> None:
        source = (
            "from __future__ import annotations\n"
            "import os.path as osp, sys\n"
            "from ..shared import (first as one, second)\n"
            "from .models import *\n"
        )
        result = extract("pkg/mod.py", source)

        assert imports(result) == [
            ("annotations", "__future__", "annotations"),
            ("osp", "os.path", None),
            ("sys", "sys", None),
            ("one", "..shared", "first"),
            ("second", "..shared", "second"),
            ("*", ".models", "*"),
        ]
        alias = symbol_named(result, "pkg.mod.osp")
        assert span(alias) == ((1, 7), (1, 21))

    @pytest.mark.parametrize(
        ("path", "module_name"),
        [
            ("app.py", "app"),
            ("pkg/sub/mod.py", "pkg.sub.mod"),
            ("pkg/__init__.py", "pkg"),
            ("__init__.py", "__init__"),
        ],
    )
    def test_module_names_follow_package_paths(
        self, path: str, module_name: str
    ) -> None:
        assert PythonSymbolRules().module_name(path) == module_name

    def test_unicode_identifiers(self) -> None:
        result = extract("i18n.py", PYTHON_UNICODE)

        greet = symbol_named(result, "i18n.grüße")
        assert greet.name == "grüße"
        assert greet.kind is SymbolKind.FUNCTION
        last_line = PYTHON_UNICODE.splitlines()[4]
        assert span(greet) == ((3, 0), (4, len(last_line.encode())))

    def test_symbols_are_recovered_from_a_file_with_syntax_errors(self) -> None:
        parsed = parse("api/broken.py", PYTHON_WITH_ERRORS)
        result = EXTRACTORS[parsed.language].extract(parsed)

        assert parsed.has_syntax_errors
        assert parsed.diagnostics
        assert outline(result) == [
            (SymbolKind.MODULE, "api.broken"),
            (SymbolKind.FUNCTION, "api.broken.broken"),
            (SymbolKind.FUNCTION, "api.broken.still_parsed"),
        ]
        assert result.diagnostics == ()

    def test_declarations_after_an_error_region_are_still_extracted(self) -> None:
        source = "class (Base):\n    def inside(self):\n        pass\n\ndef after():\n    pass\n"
        result = extract("partial.py", source)

        assert outline(result) == [
            (SymbolKind.MODULE, "partial"),
            (SymbolKind.FUNCTION, "partial.inside"),
            (SymbolKind.FUNCTION, "partial.after"),
        ]


class TestJavaScriptSymbols:
    def test_extracts_class_methods_and_bound_arrow_functions(self) -> None:
        result = extract("web/cart.js", JAVASCRIPT_SOURCE)

        assert outline(result) == [
            (SymbolKind.MODULE, "web/cart"),
            (SymbolKind.IMPORT, "web/cart.format"),
            (SymbolKind.CLASS, "web/cart.Cart"),
            (SymbolKind.METHOD, "web/cart.Cart.add"),
            (SymbolKind.METHOD, "web/cart.Cart.total"),
            (SymbolKind.FUNCTION, "web/cart.Cart.total.sum"),
        ]
        assert span(symbol_named(result, "web/cart.Cart")) == ((2, 7), (14, 1))
        assert span(symbol_named(result, "web/cart.Cart.total.sum")) == (
            (11, 10),
            (11, 47),
        )

    def test_only_named_or_bound_function_values_become_symbols(self) -> None:
        source = (
            "const add = async (a, b) => a + b;\n"
            "let Klass = class { m() {} };\n"
            "const { picked } = load(() => 1);\n"
            "items.map(function (item) { return item; });\n"
            "export default function () {}\n"
        )
        result = extract("values.js", source)

        assert outline(result) == [
            (SymbolKind.MODULE, "values"),
            (SymbolKind.FUNCTION, "values.add"),
            (SymbolKind.CLASS, "values.Klass"),
            (SymbolKind.METHOD, "values.Klass.m"),
            (SymbolKind.FUNCTION, "values.default"),
        ]
        add = symbol_named(result, "values.add")
        assert add.is_async
        assert span(add) == ((0, 6), (0, 33))

    def test_class_members_cover_fields_generators_accessors_and_private_names(
        self,
    ) -> None:
        source = (
            "class Widget {\n"
            "  onClick = async (event) => {};\n"
            "  label = 'static text';\n"
            "  static async *stream() {}\n"
            "  #secret() {}\n"
            "  get size() { return 1; }\n"
            "  set size(value) {}\n"
            "}\n"
        )
        result = extract("widget.js", source)

        assert outline(result) == [
            (SymbolKind.MODULE, "widget"),
            (SymbolKind.CLASS, "widget.Widget"),
            (SymbolKind.METHOD, "widget.Widget.onClick"),
            (SymbolKind.METHOD, "widget.Widget.stream"),
            (SymbolKind.METHOD, "widget.Widget.#secret"),
            (SymbolKind.METHOD, "widget.Widget.size"),
            (SymbolKind.METHOD, "widget.Widget.size"),
        ]
        on_click, stream = result.symbols[2], result.symbols[3]
        assert on_click.is_async and stream.is_async
        getter, setter = result.symbols[5], result.symbols[6]
        assert getter.id != setter.id

    def test_nested_functions(self) -> None:
        source = "function outer() {\n  function inner() {\n    const leaf = () => 0;\n  }\n}\n"
        result = extract("nest.js", source)

        outer = symbol_named(result, "nest.outer")
        inner = symbol_named(result, "nest.outer.inner")
        leaf = symbol_named(result, "nest.outer.inner.leaf")
        assert (inner.kind, inner.parent_id) == (SymbolKind.FUNCTION, outer.id)
        assert (leaf.kind, leaf.parent_id) == (SymbolKind.FUNCTION, inner.id)

    def test_import_forms(self) -> None:
        source = (
            'import Default, * as everything from "lib";\n'
            "import { original as renamed, plain } from './local.js';\n"
            'import "./polyfill.js";\n'
        )
        result = extract("imports.js", source)

        assert imports(result) == [
            ("Default", "lib", "default"),
            ("everything", "lib", "*"),
            ("renamed", "./local.js", "original"),
            ("plain", "./local.js", "plain"),
            ("./polyfill.js", "./polyfill.js", None),
        ]

    def test_jsx_callbacks_are_not_symbols(self) -> None:
        result = extract("web/CartView.jsx", JSX_SOURCE)

        assert outline(result) == [
            (SymbolKind.MODULE, "web/CartView"),
            (SymbolKind.FUNCTION, "web/CartView.CartView"),
        ]

    def test_columns_are_byte_offsets_after_unicode(self) -> None:
        source = 'const café = "é"; function grüße() {}\n'
        result = extract("unicode.js", source)

        greet = symbol_named(result, "unicode.grüße")
        prefix = 'const café = "é"; '
        assert greet.start == SourcePosition(line=0, column=len(prefix.encode()))
        assert greet.start.column != len(prefix)

    def test_declaration_with_a_recovered_missing_name_is_reported(self) -> None:
        parsed = parse("missing.js", "class Shape { () {} }\n")
        result = EXTRACTORS[parsed.language].extract(parsed)

        assert parsed.has_syntax_errors
        assert outline(result) == [
            (SymbolKind.MODULE, "missing"),
            (SymbolKind.CLASS, "missing.Shape"),
        ]
        assert [(d.kind, d.node_type, d.start) for d in result.diagnostics] == [
            (
                ExtractionDiagnosticKind.UNNAMED_DECLARATION,
                "method_definition",
                SourcePosition(line=0, column=13),
            )
        ]

    def test_recovers_symbols_around_an_unterminated_function(self) -> None:
        source = "function ok() {}\nfunction broken( {\nclass After {}\n"
        parsed = parse("partial.js", source)
        result = EXTRACTORS[parsed.language].extract(parsed)

        assert parsed.has_syntax_errors
        assert (SymbolKind.FUNCTION, "partial.ok") in outline(result)


class TestTypeScriptSymbols:
    def test_interfaces_use_a_dedicated_kind_and_type_only_declarations_are_skipped(
        self,
    ) -> None:
        result = extract("web/repository.ts", TYPESCRIPT_SOURCE)

        assert outline(result) == [
            (SymbolKind.MODULE, "web/repository"),
            (SymbolKind.INTERFACE, "web/repository.Repository"),
            (SymbolKind.CLASS, "web/repository.MemoryRepository"),
            (SymbolKind.METHOD, "web/repository.MemoryRepository.find"),
        ]
        assert symbol_named(result, "web/repository.MemoryRepository.find").is_async

    def test_abstract_classes_and_decorators(self) -> None:
        source = (
            "@Component({ selector: 'app' })\n"
            "export class Widget {\n"
            "  @Input() name: string;\n"
            "  @Output()\n"
            "  @Debounce(10)\n"
            "  handle(): void {}\n"
            "}\n"
            "export abstract class Shape {\n"
            "  abstract area(): number;\n"
            "}\n"
        )
        result = extract("decorated.ts", source)

        assert outline(result) == [
            (SymbolKind.MODULE, "decorated"),
            (SymbolKind.CLASS, "decorated.Widget"),
            (SymbolKind.METHOD, "decorated.Widget.handle"),
            (SymbolKind.CLASS, "decorated.Shape"),
            (SymbolKind.METHOD, "decorated.Shape.area"),
        ]
        assert symbol_named(result, "decorated.Widget").decorators == (
            "Component({ selector: 'app' })",
        )
        assert symbol_named(result, "decorated.Widget.handle").decorators == (
            "Output()",
            "Debounce(10)",
        )

    def test_generic_arrow_functions_and_overload_signatures(self) -> None:
        source = (
            "export const identity = <T,>(value: T): T => value;\n"
            "function parse(input: string): number;\n"
            "function parse(input: unknown): number { return 0; }\n"
            "type Alias = { id: string };\n"
            "enum Mode { On, Off }\n"
        )
        result = extract("generic.ts", source)

        assert outline(result) == [
            (SymbolKind.MODULE, "generic"),
            (SymbolKind.FUNCTION, "generic.identity"),
            (SymbolKind.FUNCTION, "generic.parse"),
        ]

    def test_tsx_component(self) -> None:
        result = extract("web/Badge.tsx", TSX_SOURCE)

        assert outline(result) == [
            (SymbolKind.MODULE, "web/Badge"),
            (SymbolKind.FUNCTION, "web/Badge.Badge"),
        ]

    def test_module_names_keep_paths_without_the_extension(self) -> None:
        rules = EcmaScriptSymbolRules()
        assert rules.module_name("web/Badge.tsx") == "web/Badge"
        assert rules.module_name("types/index.d.ts") == "types/index.d"


ALL_SOURCES = {
    "api/payments.py": PYTHON_SOURCE,
    "api/broken.py": PYTHON_WITH_ERRORS,
    "api/i18n.py": PYTHON_UNICODE,
    "web/cart.js": JAVASCRIPT_SOURCE,
    "web/CartView.jsx": JSX_SOURCE,
    "web/repository.ts": TYPESCRIPT_SOURCE,
    "web/Badge.tsx": TSX_SOURCE,
}


class TestSymbolModel:
    @pytest.mark.parametrize("path", sorted(ALL_SOURCES))
    def test_parent_links_and_qualified_names_are_consistent(self, path: str) -> None:
        result = extract(path, ALL_SOURCES[path])

        module, *members = result.symbols
        assert module.kind is SymbolKind.MODULE
        assert module.parent_id is None
        seen = {module.id: module}
        for symbol in members:
            parent = seen[symbol.parent_id] if symbol.parent_id else None
            assert parent is not None, symbol
            assert symbol.qualified_name == f"{parent.qualified_name}.{symbol.name}"
            assert (symbol.path, symbol.language) == (path, module.language)
            seen[symbol.id] = symbol
        assert len(seen) == len(result.symbols)

    @pytest.mark.parametrize("path", sorted(ALL_SOURCES))
    def test_symbols_hold_no_tree_sitter_objects(self, path: str) -> None:
        result = extract(path, ALL_SOURCES[path])

        for symbol in result.symbols:
            for field in dataclasses.fields(symbol):
                assert not isinstance(getattr(symbol, field.name), Node | Tree)

    def test_extraction_is_deterministic(self) -> None:
        for path, source in ALL_SOURCES.items():
            assert extract(path, source) == extract(path, source)

    def test_ids_do_not_change_when_unrelated_code_moves_declarations(self) -> None:
        before = extract("svc.py", "def handler():\n    pass\n")
        after = extract("svc.py", "import os\n\n\nX = 1\n\ndef handler():\n    pass\n")

        assert (
            symbol_named(before, "svc.handler").id
            == symbol_named(after, "svc.handler").id
        )
        assert symbol_named(before, "svc.handler").start != (
            symbol_named(after, "svc.handler").start
        )

    def test_ids_distinguish_redefinitions_paths_and_kinds(self) -> None:
        source = "def handler():\n    pass\n\ndef handler():\n    pass\n"
        first, second = extract("a.py", source).symbols[1:]
        other_path = extract("b.py", source).symbols[1]

        assert first.qualified_name == second.qualified_name
        assert len({first.id, second.id, other_path.id}) == 3

    def test_deep_nesting_does_not_recurse(self) -> None:
        depth = 300
        source = "".join(f"function f{i}() {{\n" for i in range(depth)) + "}\n" * depth
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(150)
        try:
            result = extract("deep.js", source)
        finally:
            sys.setrecursionlimit(limit)

        assert len(result.symbols) == depth + 1
        assert result.symbols[-1].qualified_name.count(".") == depth
