from pathlib import PurePosixPath

from tree_sitter import Node

from bugle.modules.code_intelligence.domain import Symbol, SymbolKind
from bugle.modules.code_intelligence.infrastructure.symbol_extraction import (
    SymbolRecorder,
    decorator_names,
    has_async_keyword,
    node_text,
)

_CLASS_DECLARATIONS = frozenset({"class_declaration", "abstract_class_declaration"})
_FUNCTION_DECLARATIONS = frozenset(
    {"function_declaration", "generator_function_declaration"}
)
_METHOD_DECLARATIONS = frozenset({"method_definition", "abstract_method_signature"})
_FUNCTION_VALUES = frozenset(
    {"function_expression", "arrow_function", "generator_function"}
)
_CLASS_FIELDS = frozenset({"field_definition", "public_field_definition"})


class EcmaScriptSymbolRules:
    """Rules for JavaScript and TypeScript, whose grammar extends JavaScript's.

    Anonymous functions and classes become symbols only when bound to a name:
    a variable, a class field (as a method), or ``export default``.
    Overload signatures, type aliases, enums and namespaces are not symbols.
    """

    def module_name(self, path: str) -> str:
        return PurePosixPath(path).with_suffix("").as_posix()

    def visit(
        self, node: Node, scope: Symbol, recorder: SymbolRecorder
    ) -> Symbol | None:
        if node.type in _CLASS_DECLARATIONS:
            return recorder.add_declaration(
                SymbolKind.CLASS, node, scope, decorators=_decorators(node)
            )
        if node.type == "interface_declaration":
            return recorder.add_declaration(SymbolKind.INTERFACE, node, scope)
        if node.type in _FUNCTION_DECLARATIONS:
            return recorder.add_declaration(SymbolKind.FUNCTION, node, scope)
        if node.type in _METHOD_DECLARATIONS:
            return recorder.add_declaration(
                SymbolKind.METHOD, node, scope, decorators=_decorators(node)
            )
        if node.type == "class" or node.type in _FUNCTION_VALUES:
            return _record_bound_value(node, scope, recorder)
        if node.type == "import_statement":
            _record_imports(node, scope, recorder)
        return None


def _record_bound_value(
    node: Node, scope: Symbol, recorder: SymbolRecorder
) -> Symbol | None:
    binding = node.parent
    if binding is None:
        return None
    kind = SymbolKind.CLASS if node.type == "class" else SymbolKind.FUNCTION
    if binding.type == "variable_declarator":
        name_node = binding.child_by_field_name("name")
        if name_node is None or name_node.type != "identifier":
            return None
        return recorder.add_declaration(
            kind, node, scope, name_node=name_node, span=binding
        )
    if binding.type in _CLASS_FIELDS:
        name_node = binding.child_by_field_name(
            "property"
        ) or binding.child_by_field_name("name")
        if kind is SymbolKind.FUNCTION:
            kind = SymbolKind.METHOD
        return recorder.add_declaration(
            kind,
            node,
            scope,
            name_node=name_node,
            span=binding,
            decorators=_decorators(binding),
        )
    if binding.type == "export_statement" and any(
        child.type == "default" for child in binding.children
    ):
        return recorder.add(
            "default", kind, node, scope, is_async=has_async_keyword(node)
        )
    return None


def _decorators(node: Node) -> tuple[str, ...]:
    """Decorators are either the node's children or, inside ``export`` statements
    and TypeScript class bodies, its preceding siblings."""
    preceding: list[Node] = []
    sibling = node.prev_named_sibling
    while sibling is not None and sibling.type == "decorator":
        preceding.append(sibling)
        sibling = sibling.prev_named_sibling
    own = [child for child in node.children if child.type == "decorator"]
    return decorator_names([*reversed(preceding), *own])


def _record_imports(statement: Node, scope: Symbol, recorder: SymbolRecorder) -> None:
    source_node = statement.child_by_field_name("source")
    if source_node is None:
        return
    source = "".join(node_text(part) for part in source_node.named_children)
    clause = next(
        (child for child in statement.named_children if child.type == "import_clause"),
        None,
    )
    if clause is None:
        recorder.add(source, SymbolKind.IMPORT, statement, scope, import_source=source)
        return
    for binding, local_name, imported_name in _import_bindings(clause):
        recorder.add(
            local_name,
            SymbolKind.IMPORT,
            binding,
            scope,
            import_source=source,
            imported_name=imported_name,
        )


def _import_bindings(clause: Node) -> list[tuple[Node, str, str]]:
    bindings: list[tuple[Node, str, str]] = []
    for part in clause.named_children:
        if part.type == "identifier":
            bindings.append((part, node_text(part), "default"))
        elif part.type == "namespace_import" and part.named_children:
            bindings.append((part, node_text(part.named_children[-1]), "*"))
        elif part.type == "named_imports":
            for specifier in part.named_children:
                name = specifier.child_by_field_name("name")
                if specifier.type != "import_specifier" or name is None:
                    continue
                alias = specifier.child_by_field_name("alias")
                local = alias if alias is not None else name
                bindings.append((specifier, node_text(local), node_text(name)))
    return bindings
