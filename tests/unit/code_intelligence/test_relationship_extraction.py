from collections.abc import Mapping
from dataclasses import dataclass

import pytest

from bugle.modules.code_intelligence.application import (
    ExtractRelationships,
    ExtractSymbols,
    ParseResult,
    ReferenceExtractor,
    RelationshipDiagnostic,
    RelationshipDiagnosticKind,
    RelationshipExtractionResult,
    SymbolExtractionResult,
)
from bugle.modules.code_intelligence.domain import (
    CodeRelationship,
    DiscoveredFile,
    Language,
    RelationshipType,
    ResolutionStatus,
    SourcePosition,
    Symbol,
    detect_language,
    file_extension,
)
from bugle.modules.code_intelligence.infrastructure import (
    TreeSitterParser,
    default_reference_extractors,
    default_symbol_extractors,
)

PARSER = TreeSitterParser()

Outcome = tuple[str, str | None, ResolutionStatus, str | None]


@dataclass(frozen=True)
class Analysis:
    result: RelationshipExtractionResult
    symbols: SymbolExtractionResult

    @property
    def by_id(self) -> dict[str, Symbol]:
        return {s.id: s for file in self.symbols.files for s in file.symbols}

    def symbol(self, qualified_name: str) -> Symbol:
        matches = [s for s in self.by_id.values() if s.qualified_name == qualified_name]
        assert len(matches) == 1, matches
        return matches[0]

    def of_type(self, relationship_type: RelationshipType) -> list[CodeRelationship]:
        return [r for r in self.result.relationships if r.type is relationship_type]

    def _outcomes(
        self, relationship_type: RelationshipType, source: str, label: str
    ) -> list[Outcome]:
        source_id = self.symbol(source).id
        return [
            (
                r.metadata[label],
                self.by_id[r.target_id].qualified_name if r.target_id else None,
                r.status,
                r.metadata.get("reason"),
            )
            for r in self.of_type(relationship_type)
            if r.source_id == source_id
        ]

    def calls_from(self, caller: str) -> list[Outcome]:
        return self._outcomes(RelationshipType.CALLS, caller, "callee")

    def imports_of(self, module: str) -> list[Outcome]:
        return self._outcomes(RelationshipType.IMPORTS, module, "local_name")


def analyse(
    files: Mapping[str, str],
    reference_extractors: Mapping[Language, ReferenceExtractor] | None = None,
) -> Analysis:
    parsed = tuple(
        PARSER.parse(
            DiscoveredFile(
                path=path,
                size_bytes=len(source.encode()),
                extension=file_extension(path),
                language=detect_language(path),
            ),
            source.encode(),
        )
        for path, source in files.items()
    )
    parse_result = ParseResult(parsed=parsed, failures=())
    symbols = ExtractSymbols(default_symbol_extractors()).extract(parse_result)
    extractors = (
        default_reference_extractors()
        if reference_extractors is None
        else reference_extractors
    )
    result = ExtractRelationships(extractors).extract(parse_result, symbols)
    return Analysis(result=result, symbols=symbols)


RESOLVED = ResolutionStatus.RESOLVED
UNRESOLVED = ResolutionStatus.UNRESOLVED
PARTIAL = ResolutionStatus.PARTIALLY_RESOLVED


class TestContainment:
    SOURCE = (
        "import os\n"
        "\n"
        "class Order:\n"
        "    class Line:\n"
        "        pass\n"
        "\n"
        "    def total(self):\n"
        "        def add(a, b):\n"
        "            return a + b\n"
        "        return add(1, 2)\n"
        "\n"
        "def place():\n"
        "    pass\n"
    )

    def test_module_class_and_method_containment_follows_symbol_parents(self) -> None:
        analysis = analyse({"shop/orders.py": self.SOURCE})

        pairs = [
            (
                analysis.by_id[r.source_id].qualified_name,
                analysis.by_id[r.target_id].name,
            )
            for r in analysis.of_type(RelationshipType.CONTAINS)
            if r.target_id is not None
        ]
        assert pairs == [
            ("shop.orders", "os"),
            ("shop.orders", "Order"),
            ("shop.orders.Order", "Line"),
            ("shop.orders.Order", "total"),
            ("shop.orders.Order.total", "add"),
            ("shop.orders", "place"),
        ]

    def test_containment_is_resolved_and_located_at_the_child(self) -> None:
        analysis = analyse({"shop/orders.py": self.SOURCE})
        total = analysis.symbol("shop.orders.Order.total")

        relationship = next(
            r
            for r in analysis.of_type(RelationshipType.CONTAINS)
            if r.target_id == total.id
        )
        assert relationship.source_id == total.parent_id
        assert relationship.status is RESOLVED
        assert (relationship.start, relationship.end) == (total.start, total.end)
        assert relationship.metadata == {}

    def test_every_parented_symbol_has_exactly_one_containment(self) -> None:
        analysis = analyse({"shop/orders.py": self.SOURCE, "web/a.ts": TS_CART})

        contained = [r.target_id for r in analysis.of_type(RelationshipType.CONTAINS)]
        parented = [s.id for s in analysis.by_id.values() if s.parent_id is not None]
        assert sorted(contained) == sorted(parented)


TS_CART = """\
import { format as fmt } from "./format";
export class Cart {
  total(): string { return fmt(this.sum()); }
  sum(): number { return 0; }
}
"""


class TestPythonImports:
    def test_absolute_relative_aliased_and_external_imports(self) -> None:
        analysis = analyse(
            {
                "shop/__init__.py": "",
                "shop/models.py": "class Order:\n    pass\n",
                "shop/util/__init__.py": "",
                "shop/util/money.py": "def cents(v):\n    return v\n",
                "shop/util/report.py": (
                    "import shop.models as m\n"
                    "from . import money\n"
                    "from .money import cents as to_cents\n"
                    "from ..models import Order\n"
                    "from ...outside import thing\n"
                    "import requests\n"
                    "from shop.models import *\n"
                ),
            }
        )

        assert analysis.imports_of("shop.util.report") == [
            ("m", "shop.models", RESOLVED, None),
            ("money", "shop.util.money", RESOLVED, None),
            ("to_cents", "shop.util.money.cents", RESOLVED, None),
            ("Order", "shop.models.Order", RESOLVED, None),
            ("thing", None, UNRESOLVED, "module_not_found"),
            ("requests", None, UNRESOLVED, "external_module"),
            ("*", "shop.models", RESOLVED, None),
        ]

    def test_missing_member_keeps_the_module_as_a_partial_target(self) -> None:
        analysis = analyse(
            {
                "app/models.py": "class Order:\n    pass\n",
                "app/main.py": "from app.models import Invoice\n",
            }
        )

        [relationship] = analysis.of_type(RelationshipType.IMPORTS)
        assert relationship.status is PARTIAL
        assert relationship.target_id == analysis.symbol("app.models").id
        assert dict(relationship.metadata) == {
            "import_symbol_id": analysis.symbol("app.main.Invoice").id,
            "local_name": "Invoice",
            "import_source": "app.models",
            "imported_name": "Invoice",
            "reason": "member_not_found",
        }

    def test_package_re_exports_are_followed(self) -> None:
        analysis = analyse(
            {
                "app/__init__.py": "from .services import process\n",
                "app/services.py": "def process():\n    pass\n",
                "main.py": "from app import process\n",
            }
        )

        assert analysis.imports_of("main") == [
            ("process", "app.services.process", RESOLVED, None)
        ]

    def test_import_cycles_are_reported_not_followed(self) -> None:
        analysis = analyse(
            {"a.py": "from b import thing\n", "b.py": "from a import thing\n"}
        )

        assert analysis.imports_of("a") == [("thing", "b", PARTIAL, "import_cycle")]

    def test_src_layout_packages_resolve(self) -> None:
        analysis = analyse(
            {
                "src/app/core.py": "def run():\n    pass\n",
                "tests/test_core.py": "from app.core import run\n",
            }
        )

        assert analysis.imports_of("tests.test_core") == [
            ("run", "src.app.core.run", RESOLVED, None)
        ]


class TestEcmaScriptImports:
    def test_javascript_default_namespace_named_and_side_effect_imports(self) -> None:
        analysis = analyse(
            {
                "web/format.js": "export default function (v) { return v; }\n",
                "web/util/index.js": "export function round(v) { return v; }\n",
                "web/cart.js": "export default class Cart {}\n",
                "web/app.js": (
                    'import format from "./format.js";\n'
                    'import * as util from "./util";\n'
                    'import { round as r } from "./util/index.js";\n'
                    'import Cart from "./cart";\n'
                    'import "./polyfill";\n'
                    'import React from "react";\n'
                ),
            }
        )

        assert analysis.imports_of("web/app") == [
            ("format", "web/format.default", RESOLVED, None),
            ("util", "web/util/index", RESOLVED, None),
            ("r", "web/util/index.round", RESOLVED, None),
            ("Cart", "web/cart", PARTIAL, "member_not_found"),
            ("./polyfill", None, UNRESOLVED, "module_not_found"),
            ("React", None, UNRESOLVED, "external_module"),
        ]

    def test_typescript_imports_resolve_across_javascript_and_typescript(
        self,
    ) -> None:
        analysis = analyse(
            {
                "src/types.ts": "export interface Repository { find(): void }\n",
                "src/legacy.js": "export function load() {}\n",
                "src/lib/api.ts": (
                    'import type { Repository } from "../types.js";\n'
                    'import { load } from "../legacy";\n'
                    'import { escape } from "../../outside";\n'
                ),
            }
        )

        assert analysis.imports_of("src/lib/api") == [
            ("Repository", "src/types.Repository", RESOLVED, None),
            ("load", "src/legacy.load", RESOLVED, None),
            ("escape", None, UNRESOLVED, "module_not_found"),
        ]

    def test_ambiguous_module_paths_are_unresolved(self) -> None:
        analysis = analyse(
            {
                "web/util.js": "export function a() {}\n",
                "web/util.ts": "export function a() {}\n",
                "web/app.ts": 'import { a } from "./util";\n',
            }
        )

        assert analysis.imports_of("web/app") == [("a", None, UNRESOLVED, "ambiguous")]


class TestPythonCalls:
    def test_function_member_and_nested_calls(self) -> None:
        analysis = analyse(
            {
                "shop/models.py": (
                    "class Order:\n"
                    "    @classmethod\n"
                    "    def create(cls, total):\n"
                    "        return cls.validate(total)\n"
                    "\n"
                    "    def validate(self, total):\n"
                    "        return total\n"
                    "\n"
                    "def make(total):\n"
                    "    pass\n"
                ),
                "shop/service.py": (
                    "import shop.models as models\n"
                    "from shop.models import Order\n"
                    "\n"
                    "def checkout(cart):\n"
                    "    return Order.create(models.make(summarise(cart)))\n"
                    "\n"
                    "def summarise(cart):\n"
                    "    return len(cart)\n"
                ),
            }
        )

        assert analysis.calls_from("shop.service.checkout") == [
            ("Order.create", "shop.models.Order.create", RESOLVED, None),
            ("models.make", "shop.models.make", RESOLVED, None),
            ("summarise", "shop.service.summarise", RESOLVED, None),
        ]
        assert analysis.calls_from("shop.service.summarise") == [
            ("len", None, UNRESOLVED, "unknown_name")
        ]
        assert analysis.calls_from("shop.models.Order.create") == [
            ("cls.validate", "shop.models.Order.validate", RESOLVED, None)
        ]

    def test_self_resolves_only_for_the_methods_own_first_parameter(self) -> None:
        analysis = analyse(
            {
                "svc.py": (
                    "class Service:\n"
                    "    def run(self):\n"
                    "        self.step()\n"
                    "        self.inherited()\n"
                    "        later = lambda: self.step()\n"
                    "        def nested(self):\n"
                    "            self.step()\n"
                    "\n"
                    "    @staticmethod\n"
                    "    def helper(self):\n"
                    "        self.step()\n"
                    "\n"
                    "    def step(self):\n"
                    "        pass\n"
                )
            }
        )

        assert analysis.calls_from("svc.Service.run") == [
            ("self.step", "svc.Service.step", RESOLVED, None),
            ("self.inherited", None, UNRESOLVED, "member_not_found"),
            ("self.step", "svc.Service.step", RESOLVED, None),
        ]
        assert analysis.calls_from("svc.Service.run.nested") == [
            ("self.step", None, UNRESOLVED, "unknown_receiver")
        ]
        assert analysis.calls_from("svc.Service.helper") == [
            ("self.step", None, UNRESOLVED, "unknown_receiver")
        ]

    def test_scope_sensitive_resolution(self) -> None:
        analysis = analyse(
            {
                "jobs.py": (
                    "def process(item):\n"
                    "    pass\n"
                    "\n"
                    "def persist():\n"
                    "    pass\n"
                    "\n"
                    "def nearest():\n"
                    "    def process(item):\n"
                    "        pass\n"
                    "    process(1)\n"
                    "\n"
                    "def shadowed(process):\n"
                    "    process(1)\n"
                    "\n"
                    "def assigned():\n"
                    "    for process in handlers:\n"
                    "        process(1)\n"
                    "\n"
                    "class Worker:\n"
                    "    class Batch:\n"
                    "        pass\n"
                    "\n"
                    "    def persist(self):\n"
                    "        pass\n"
                    "\n"
                    "    def run(self):\n"
                    "        persist()\n"
                    "        process(2)\n"
                    "        Batch()\n"
                )
            }
        )

        assert analysis.calls_from("jobs.nearest") == [
            ("process", "jobs.nearest.process", RESOLVED, None)
        ]
        assert analysis.calls_from("jobs.shadowed") == [
            ("process", None, UNRESOLVED, "shadowed_by_local_binding")
        ]
        assert analysis.calls_from("jobs.assigned") == [
            ("process", None, UNRESOLVED, "shadowed_by_local_binding")
        ]
        assert analysis.calls_from("jobs.Worker.run") == [
            ("persist", "jobs.persist", RESOLVED, None),
            ("process", "jobs.process", RESOLVED, None),
            ("Batch", None, UNRESOLVED, "unknown_name"),
        ]

    def test_duplicate_names_resolve_per_module_and_never_repository_wide(
        self,
    ) -> None:
        analysis = analyse(
            {
                "a.py": "def process():\n    pass\n\ndef run():\n    process()\n",
                "b.py": "def process():\n    pass\n\ndef run():\n    process()\n",
                "c.py": "def run():\n    process()\n",
                "d.py": (
                    "def process():\n    pass\n\n"
                    "def process():\n    pass\n\n"
                    "def run():\n    process()\n"
                ),
            }
        )

        assert analysis.calls_from("a.run") == [
            ("process", "a.process", RESOLVED, None)
        ]
        assert analysis.calls_from("b.run") == [
            ("process", "b.process", RESOLVED, None)
        ]
        assert analysis.calls_from("c.run") == [
            ("process", None, UNRESOLVED, "unknown_name")
        ]
        assert analysis.calls_from("d.run") == [
            ("process", None, UNRESOLVED, "ambiguous")
        ]

    def test_unresolved_calls_keep_the_expression_and_location(self) -> None:
        source = "import requests\n\ndef fetch(handlers):\n    handlers[0](requests.get('u'))\n"
        analysis = analyse({"net.py": source})

        calls = analysis.of_type(RelationshipType.CALLS)
        assert analysis.calls_from("net.fetch") == [
            ("handlers[0]", None, UNRESOLVED, "dynamic_callee"),
            ("requests.get", None, UNRESOLVED, "external_module"),
        ]
        dynamic, external = calls
        assert (dynamic.start, dynamic.end) == (
            SourcePosition(3, 4),
            SourcePosition(3, 34),
        )
        assert external.start == SourcePosition(3, 16)
        assert dict(external.metadata) == {
            "callee": "requests.get",
            "name": "get",
            "receiver": "requests",
            "reason": "external_module",
        }
        assert all(r.target_id is None for r in calls)

    def test_calls_are_recovered_around_syntax_errors(self) -> None:
        source = (
            "def helper():\n"
            "    pass\n"
            "\n"
            "def broken(:\n"
            "    helper()\n"
            "\n"
            "def intact():\n"
            "    return helper()\n"
            "\n"
            "trailing = (\n"
        )
        analysis = analyse({"partial.py": source})

        for caller in ("partial.broken", "partial.intact"):
            assert analysis.calls_from(caller) == [
                ("helper", "partial.helper", RESOLVED, None)
            ], caller


class TestEcmaScriptCalls:
    def test_javascript_calls_through_imports_classes_and_this(self) -> None:
        analysis = analyse(
            {
                "web/util.js": "export function round(v) { return v; }\n",
                "web/cart.js": (
                    'import * as util from "./util.js";\n'
                    'import { round } from "./util.js";\n'
                    "export class Cart {\n"
                    "  total(items) {\n"
                    "    const sum = () => this.add(round(util.round(1)));\n"
                    "    items.forEach(function () { this.add(2); });\n"
                    "    return new Cart().add(sum());\n"
                    "  }\n"
                    "  add(n) { return n; }\n"
                    "}\n"
                ),
            }
        )

        assert analysis.calls_from("web/cart.Cart.total.sum") == [
            ("this.add", "web/cart.Cart.add", RESOLVED, None),
            ("round", "web/util.round", RESOLVED, None),
            ("util.round", "web/util.round", RESOLVED, None),
        ]
        assert analysis.calls_from("web/cart.Cart.total") == [
            ("items.forEach", None, UNRESOLVED, "unknown_receiver"),
            ("this.add", None, UNRESOLVED, "unknown_receiver"),
            ("new Cart().add", None, UNRESOLVED, "unknown_receiver"),
            ("Cart", "web/cart.Cart", RESOLVED, None),
            ("sum", "web/cart.Cart.total.sum", RESOLVED, None),
        ]
        constructor = next(
            r
            for r in analysis.of_type(RelationshipType.CALLS)
            if r.metadata["callee"] == "Cart"
        )
        assert constructor.metadata["constructor_call"] == "true"

    def test_javascript_bindings_shadow_declarations(self) -> None:
        analysis = analyse(
            {
                "web/jobs.js": (
                    "function process() {}\n"
                    "function a(process) { process(); }\n"
                    "function b({ process }) { process(); }\n"
                    "function c() { const [process] = list; process(); }\n"
                    "function d() { try {} catch (process) { process(); } }\n"
                    "const e = (process) => process();\n"
                    "function f() { import('./lazy.js'); process(); }\n"
                )
            }
        )

        for caller in ("a", "b", "c", "d", "e"):
            assert analysis.calls_from(f"web/jobs.{caller}") == [
                ("process", None, UNRESOLVED, "shadowed_by_local_binding")
            ], caller
        assert analysis.calls_from("web/jobs.f") == [
            ("process", "web/jobs.process", RESOLVED, None)
        ]

    def test_typescript_calls(self) -> None:
        analysis = analyse(
            {
                "web/format.ts": "export function format(v: number): string { return ''; }\n",
                "web/cart.ts": TS_CART,
            }
        )

        assert analysis.calls_from("web/cart.Cart.total") == [
            ("fmt", "web/format.format", RESOLVED, None),
            ("this.sum", "web/cart.Cart.sum", RESOLVED, None),
        ]

    def test_calls_are_recovered_around_syntax_errors(self) -> None:
        source = (
            "function helper() {}\nfunction ok() { helper(); }\nfunction broken( {\n"
        )
        analysis = analyse({"web/partial.js": source})

        assert analysis.calls_from("web/partial.ok") == [
            ("helper", "web/partial.helper", RESOLVED, None)
        ]


MIXED_REPOSITORY = {
    "shop/service.py": "from shop.models import make\n\ndef run():\n    make()\n",
    "shop/models.py": "def make():\n    pass\n",
    "web/cart.ts": TS_CART,
    "web/format.ts": "export function format(v) { return v; }\n",
}


class TestExtractRelationships:
    def test_results_are_deterministic_and_grouped_by_path(self) -> None:
        first = analyse(MIXED_REPOSITORY).result
        second = analyse(dict(reversed(MIXED_REPOSITORY.items()))).result

        assert first == second
        paths = [r.path for r in first.relationships]
        assert paths == sorted(paths)
        assert len({r.id for r in first.relationships}) == len(first.relationships)

    def test_call_ids_survive_unrelated_edits(self) -> None:
        before = analyse({"m.py": "def a():\n    pass\n\ndef b():\n    a()\n    a()\n"})
        after = analyse(
            {
                "m.py": "import os\n\nX = 1\n\ndef a():\n    pass\n\ndef b():\n    a()\n    a()\n"
            }
        )

        def call_ids(analysis: Analysis) -> list[str]:
            return [r.id for r in analysis.of_type(RelationshipType.CALLS)]

        assert call_ids(before) == call_ids(after)
        assert len(set(call_ids(before))) == 2

    def test_languages_without_a_reference_extractor_still_get_containment_and_imports(
        self,
    ) -> None:
        analysis = analyse(
            MIXED_REPOSITORY,
            reference_extractors={
                Language.PYTHON: default_reference_extractors()[Language.PYTHON]
            },
        )

        assert analysis.result.diagnostics == (
            RelationshipDiagnostic(
                RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE,
                "web/cart.ts",
                Language.TYPESCRIPT,
            ),
            RelationshipDiagnostic(
                RelationshipDiagnosticKind.UNSUPPORTED_LANGUAGE,
                "web/format.ts",
                Language.TYPESCRIPT,
            ),
        )
        ts_types = {
            r.type for r in analysis.result.relationships if r.path == "web/cart.ts"
        }
        assert ts_types == {RelationshipType.CONTAINS, RelationshipType.IMPORTS}
        assert analysis.calls_from("shop.service.run") == [
            ("make", "shop.models.make", RESOLVED, None)
        ]

    def test_parsed_files_without_symbols_are_reported(self) -> None:
        analysis = analyse(MIXED_REPOSITORY)
        extra = DiscoveredFile(
            path="extra.py", size_bytes=8, extension=".py", language=Language.PYTHON
        )
        parse_only = ParseResult(
            parsed=(PARSER.parse(extra, b"print()\n"),),
            failures=(),
        )

        result = ExtractRelationships(default_reference_extractors()).extract(
            parse_only, analysis.symbols
        )

        assert result.diagnostics == (
            RelationshipDiagnostic(
                RelationshipDiagnosticKind.MISSING_SYMBOLS, "extra.py", Language.PYTHON
            ),
        )

    @pytest.mark.parametrize("relationship_type", list(RelationshipType))
    def test_every_relationship_type_is_produced(
        self, relationship_type: RelationshipType
    ) -> None:
        assert analyse(MIXED_REPOSITORY).of_type(relationship_type)
