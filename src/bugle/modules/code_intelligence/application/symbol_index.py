from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable

from bugle.modules.code_intelligence.application.symbol_extraction import FileSymbols
from bugle.modules.code_intelligence.domain import (
    Language,
    SourcePosition,
    Symbol,
    SymbolKind,
)

_ECMASCRIPT_LANGUAGES = frozenset({Language.JAVASCRIPT, Language.TYPESCRIPT})


def module_namespace(language: Language) -> str:
    """Languages whose modules can import one another share a namespace."""
    return "ecmascript" if language in _ECMASCRIPT_LANGUAGES else language.value


def _point(position: SourcePosition) -> tuple[int, int]:
    return (position.line, position.column)


class SymbolIndex:
    """Lookups over extracted symbols across a repository."""

    def __init__(self, files: Iterable[FileSymbols]) -> None:
        self._by_id: dict[str, Symbol] = {}
        self._children: dict[tuple[str, str], list[Symbol]] = defaultdict(list)
        self._scopes: dict[str, list[Symbol]] = defaultdict(list)
        self._modules_by_path: dict[str, Symbol] = {}
        self._modules_by_name: dict[tuple[str, str], list[Symbol]] = defaultdict(list)
        for file in files:
            for symbol in file.symbols:
                self._add(symbol)
        for children in self._scopes.values():
            children.sort(key=lambda child: _point(child.start))
        self._scope_starts = {
            scope_id: [_point(child.start) for child in children]
            for scope_id, children in self._scopes.items()
        }

    def _add(self, symbol: Symbol) -> None:
        self._by_id[symbol.id] = symbol
        if symbol.kind is SymbolKind.MODULE:
            self._modules_by_path[symbol.path] = symbol
            key = (module_namespace(symbol.language), symbol.qualified_name)
            self._modules_by_name[key].append(symbol)
            return
        if symbol.parent_id is None:
            return
        self._children[(symbol.parent_id, symbol.name)].append(symbol)
        if symbol.kind is not SymbolKind.IMPORT:
            self._scopes[symbol.parent_id].append(symbol)

    def parent(self, symbol: Symbol) -> Symbol | None:
        return self._by_id.get(symbol.parent_id) if symbol.parent_id else None

    def module_for(self, path: str) -> Symbol | None:
        return self._modules_by_path.get(path)

    def modules_named(self, language: Language, qualified_name: str) -> list[Symbol]:
        return self._modules_by_name.get(
            (module_namespace(language), qualified_name), []
        )

    def children_named(
        self, scope: Symbol, name: str, kinds: frozenset[SymbolKind]
    ) -> list[Symbol]:
        return [
            child
            for child in self._children.get((scope.id, name), [])
            if child.kind in kinds
        ]

    def innermost_scope(self, path: str, position: SourcePosition) -> Symbol | None:
        """The deepest non-import symbol in ``path`` whose span contains ``position``."""
        scope = self.module_for(path)
        while scope is not None:
            child = self._containing_child(scope, position)
            if child is None:
                return scope
            scope = child
        return None

    def _containing_child(
        self, scope: Symbol, position: SourcePosition
    ) -> Symbol | None:
        children = self._scopes.get(scope.id)
        if not children:
            return None
        point = _point(position)
        index = bisect_right(self._scope_starts[scope.id], point) - 1
        if index < 0:
            return None
        candidate = children[index]
        return candidate if point < _point(candidate.end) else None
