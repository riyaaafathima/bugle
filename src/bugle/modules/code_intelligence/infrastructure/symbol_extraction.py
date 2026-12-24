from collections import Counter
from collections.abc import Iterable
from typing import Protocol

from tree_sitter import Node, Point

from bugle.modules.code_intelligence.application import (
    ExtractionDiagnostic,
    ExtractionDiagnosticKind,
    FileSymbols,
    ParsedFile,
)
from bugle.modules.code_intelligence.domain import (
    SourcePosition,
    Symbol,
    SymbolKind,
    symbol_id,
)


class SymbolRecorder:
    """Collects one file's symbols, deriving qualified names, positions and IDs."""

    def __init__(self, parsed: ParsedFile) -> None:
        self._parsed = parsed
        self._symbols: list[Symbol] = []
        self._diagnostics: list[ExtractionDiagnostic] = []
        self._occurrences: Counter[tuple[SymbolKind, str]] = Counter()

    def add(
        self,
        name: str,
        kind: SymbolKind,
        span: Node,
        parent: Symbol | None,
        *,
        is_async: bool = False,
        decorators: tuple[str, ...] = (),
        import_source: str | None = None,
        imported_name: str | None = None,
    ) -> Symbol:
        qualified_name = name if parent is None else f"{parent.qualified_name}.{name}"
        occurrence = self._occurrences[(kind, qualified_name)]
        self._occurrences[(kind, qualified_name)] += 1
        symbol = Symbol(
            id=symbol_id(self._parsed.path, kind, qualified_name, occurrence),
            name=name,
            kind=kind,
            language=self._parsed.language,
            path=self._parsed.path,
            qualified_name=qualified_name,
            start=source_position(span.start_point),
            end=source_position(span.end_point),
            parent_id=parent.id if parent is not None else None,
            is_async=is_async,
            decorators=decorators,
            import_source=import_source,
            imported_name=imported_name,
        )
        self._symbols.append(symbol)
        return symbol

    def add_declaration(
        self,
        kind: SymbolKind,
        declaration: Node,
        parent: Symbol,
        *,
        name_node: Node | None = None,
        span: Node | None = None,
        decorators: tuple[str, ...] = (),
    ) -> Symbol | None:
        """Record a declaration named by ``name_node`` or its ``name`` field.

        A missing name, or one inserted by error recovery, is reported as a
        diagnostic instead of producing a symbol.
        """
        name_node = name_node or declaration.child_by_field_name("name")
        if name_node is None or name_node.is_missing or not node_text(name_node):
            self._diagnostics.append(
                ExtractionDiagnostic(
                    kind=ExtractionDiagnosticKind.UNNAMED_DECLARATION,
                    node_type=declaration.type,
                    start=source_position(declaration.start_point),
                )
            )
            return None
        return self.add(
            node_text(name_node),
            kind,
            span or declaration,
            parent,
            is_async=has_async_keyword(declaration),
            decorators=decorators,
        )

    def result(self) -> FileSymbols:
        return FileSymbols(
            path=self._parsed.path,
            language=self._parsed.language,
            symbols=tuple(self._symbols),
            diagnostics=tuple(self._diagnostics),
        )


class SymbolRules(Protocol):
    """Language-specific knowledge of which syntax nodes declare symbols."""

    def module_name(self, path: str) -> str: ...

    def visit(
        self, node: Node, scope: Symbol, recorder: SymbolRecorder
    ) -> Symbol | None:
        """Record any symbols ``node`` declares.

        Return the symbol enclosing ``node``'s descendants if ``node`` opens a
        new scope, otherwise None to keep ``scope``.
        """
        ...


class TreeSitterSymbolExtractor:
    """Walks a syntax tree in source order, applying language rules to each node.

    The walk is iterative and visits ERROR subtrees too, so declarations that
    survive error recovery are still extracted.
    """

    def __init__(self, rules: SymbolRules) -> None:
        self._rules = rules

    def extract(self, parsed: ParsedFile) -> FileSymbols:
        recorder = SymbolRecorder(parsed)
        root = parsed.root_node
        module = recorder.add(
            self._rules.module_name(parsed.path), SymbolKind.MODULE, root, None
        )
        pending = [(child, module) for child in reversed(root.named_children)]
        while pending:
            node, scope = pending.pop()
            child_scope = self._rules.visit(node, scope, recorder) or scope
            pending.extend(
                (child, child_scope) for child in reversed(node.named_children)
            )
        return recorder.result()


def node_text(node: Node) -> str:
    return (node.text or b"").decode("utf-8", errors="replace")


def has_async_keyword(node: Node) -> bool:
    return any(child.type == "async" for child in node.children)


def decorator_names(decorators: Iterable[Node]) -> tuple[str, ...]:
    """Decorator expressions as written, without the ``@``."""
    return tuple(
        node_text(decorator.named_children[0])
        for decorator in decorators
        if decorator.named_children
    )


def source_position(point: Point) -> SourcePosition:
    return SourcePosition(line=point.row, column=point.column)
