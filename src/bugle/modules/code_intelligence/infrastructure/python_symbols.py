from pathlib import PurePosixPath

from tree_sitter import Node

from bugle.modules.code_intelligence.domain import Symbol, SymbolKind
from bugle.modules.code_intelligence.infrastructure.symbol_extraction import (
    SymbolRecorder,
    decorator_names,
    node_text,
)

_IMPORT_STATEMENTS = frozenset(
    {"import_statement", "import_from_statement", "future_import_statement"}
)


class PythonSymbolRules:
    def module_name(self, path: str) -> str:
        """``pkg/sub/mod.py`` becomes ``pkg.sub.mod`` and ``pkg/__init__.py`` ``pkg``."""
        parts = PurePosixPath(path).with_suffix("").parts
        if len(parts) > 1 and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)

    def visit(
        self, node: Node, scope: Symbol, recorder: SymbolRecorder
    ) -> Symbol | None:
        if node.type == "class_definition":
            return self._record_definition(node, SymbolKind.CLASS, scope, recorder)
        if node.type == "function_definition":
            kind = SymbolKind.METHOD if _is_class_member(node) else SymbolKind.FUNCTION
            return self._record_definition(node, kind, scope, recorder)
        if node.type in _IMPORT_STATEMENTS:
            _record_imports(node, scope, recorder)
        return None

    def _record_definition(
        self, node: Node, kind: SymbolKind, scope: Symbol, recorder: SymbolRecorder
    ) -> Symbol | None:
        definition = _with_decorators(node)
        decorators = (
            child for child in definition.children if child.type == "decorator"
        )
        return recorder.add_declaration(
            kind, node, scope, span=definition, decorators=decorator_names(decorators)
        )


def _with_decorators(node: Node) -> Node:
    parent = node.parent
    return (
        parent if parent is not None and parent.type == "decorated_definition" else node
    )


def _is_class_member(node: Node) -> bool:
    body = _with_decorators(node).parent
    return (
        body is not None
        and body.type == "block"
        and body.parent is not None
        and body.parent.type == "class_definition"
    )


def _record_imports(statement: Node, scope: Symbol, recorder: SymbolRecorder) -> None:
    source_module = _source_module(statement)
    if any(child.type == "wildcard_import" for child in statement.children):
        recorder.add(
            "*",
            SymbolKind.IMPORT,
            statement,
            scope,
            import_source=source_module,
            imported_name="*",
        )
    for imported in statement.children_by_field_name("name"):
        target = (
            imported.child_by_field_name("name")
            if imported.type == "aliased_import"
            else imported
        )
        if target is None or target.is_missing:
            continue
        alias = imported.child_by_field_name("alias")
        target_name = node_text(target)
        recorder.add(
            node_text(alias) if alias is not None else target_name,
            SymbolKind.IMPORT,
            imported,
            scope,
            import_source=source_module or target_name,
            imported_name=target_name if source_module is not None else None,
        )


def _source_module(statement: Node) -> str | None:
    """The ``from`` module, or None for ``import a.b``, which names modules directly."""
    if statement.type == "future_import_statement":
        return "__future__"
    module = statement.child_by_field_name("module_name")
    return node_text(module) if module is not None else None
