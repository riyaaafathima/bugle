from collections.abc import Iterable, Iterator

from tree_sitter import Node

from bugle.modules.code_intelligence.application import CallSite
from bugle.modules.code_intelligence.infrastructure.ecmascript_symbols import (
    CLASS_FIELDS,
    FUNCTION_VALUES,
)
from bugle.modules.code_intelligence.infrastructure.reference_extraction import (
    call_site,
    pattern_names,
)

_CALLEE_FIELDS = {"call_expression": "function", "new_expression": "constructor"}
_NOT_CALLS = frozenset({"import"})
_NAMES = frozenset({"identifier", "shorthand_property_identifier_pattern"})
_PATTERN_CONTAINERS = frozenset({"object_pattern", "array_pattern", "rest_pattern"})
_PATTERN_FIELDS = {
    "pair_pattern": "value",
    "object_assignment_pattern": "left",
    "assignment_pattern": "left",
    "required_parameter": "pattern",
    "optional_parameter": "pattern",
}
_BINDING_FIELDS = {
    "catch_clause": "parameter",
    "for_in_statement": "left",
    "arrow_function": "parameter",
}
_INSTANCE_SCOPES = frozenset({"method_definition", *CLASS_FIELDS})
_OTHER_RECEIVER_SCOPES = frozenset(
    {
        "function_declaration",
        "function_expression",
        "generator_function",
        "generator_function_declaration",
        "class_static_block",
        "program",
    }
)
_DECLARED_VALUES = frozenset({"class", *FUNCTION_VALUES})


class EcmaScriptReferenceRules:
    """Call sites and bindings for JavaScript and TypeScript.

    Dynamic ``import()`` is a module load, not a call. Declarators whose value
    is a function or class are symbols, not local bindings.
    """

    def call_site(self, node: Node) -> CallSite | None:
        field = _CALLEE_FIELDS.get(node.type)
        callee = node.child_by_field_name(field) if field is not None else None
        if callee is None or callee.type in _NOT_CALLS:
            return None
        is_constructor_call = node.type == "new_expression"
        if callee.type == "identifier":
            return call_site(
                node,
                callee,
                name=callee,
                receiver=None,
                is_constructor_call=is_constructor_call,
            )
        if callee.type == "member_expression":
            receiver = callee.child_by_field_name("object")
            return call_site(
                node,
                callee,
                name=callee.child_by_field_name("property"),
                receiver=receiver,
                receiver_is_instance=receiver is not None
                and receiver.type == "this"
                and _this_is_instance(node),
                is_constructor_call=is_constructor_call,
            )
        return call_site(
            node,
            callee,
            name=None,
            receiver=None,
            is_constructor_call=is_constructor_call,
        )

    def binding_names(self, node: Node) -> Iterable[Node]:
        if node.type == "formal_parameters":
            return (
                name for parameter in node.named_children for name in _names(parameter)
            )
        if node.type == "variable_declarator":
            value = node.child_by_field_name("value")
            if value is not None and value.type in _DECLARED_VALUES:
                return ()
            return _names(node.child_by_field_name("name"))
        field = _BINDING_FIELDS.get(node.type)
        if field is None:
            return ()
        return _names(node.child_by_field_name(field))


def _names(pattern: Node | None) -> Iterator[Node]:
    return pattern_names(
        pattern,
        names=_NAMES,
        containers=_PATTERN_CONTAINERS,
        fields=_PATTERN_FIELDS,
    )


def _this_is_instance(node: Node) -> bool:
    """``this`` is the instance inside a method or field initialiser, including
    arrow functions there, but not inside a nested ``function``."""
    current = node.parent
    while current is not None:
        if current.type in _INSTANCE_SCOPES:
            return True
        if current.type in _OTHER_RECEIVER_SCOPES:
            return False
        current = current.parent
    return False
