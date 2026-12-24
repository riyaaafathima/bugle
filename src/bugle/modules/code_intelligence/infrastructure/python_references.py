from collections.abc import Iterable, Iterator

from tree_sitter import Node

from bugle.modules.code_intelligence.application import CallSite
from bugle.modules.code_intelligence.infrastructure.python_symbols import (
    is_class_member,
    with_decorators,
)
from bugle.modules.code_intelligence.infrastructure.reference_extraction import (
    call_site,
    pattern_names,
)
from bugle.modules.code_intelligence.infrastructure.symbol_extraction import (
    decorator_names,
    node_text,
)

_PATTERN_CONTAINERS = frozenset(
    {
        "pattern_list",
        "tuple_pattern",
        "list_pattern",
        "tuple",
        "list",
        "as_pattern_target",
        "list_splat_pattern",
        "dictionary_splat_pattern",
        "parenthesized_expression",
    }
)
_PATTERN_FIELDS = {"default_parameter": "name", "typed_default_parameter": "name"}
_BINDING_FIELDS = {
    "assignment": "left",
    "augmented_assignment": "left",
    "for_statement": "left",
    "for_in_clause": "left",
    "as_pattern": "alias",
    "named_expression": "name",
}
_PARAMETER_LISTS = frozenset({"parameters", "lambda_parameters"})


class PythonReferenceRules:
    def call_site(self, node: Node) -> CallSite | None:
        if node.type != "call":
            return None
        callee = node.child_by_field_name("function")
        if callee is None:
            return None
        if callee.type == "identifier":
            return call_site(node, callee, name=callee, receiver=None)
        if callee.type == "attribute":
            receiver = callee.child_by_field_name("object")
            return call_site(
                node,
                callee,
                name=callee.child_by_field_name("attribute"),
                receiver=receiver,
                receiver_is_instance=_is_instance_receiver(receiver),
            )
        return call_site(node, callee, name=None, receiver=None)

    def binding_names(self, node: Node) -> Iterable[Node]:
        if node.type in _PARAMETER_LISTS:
            return (
                name for parameter in node.named_children for name in _names(parameter)
            )
        field = _BINDING_FIELDS.get(node.type)
        if field is None:
            return ()
        return _names(node.child_by_field_name(field))


def _names(pattern: Node | None) -> Iterator[Node]:
    if pattern is not None and pattern.type == "typed_parameter":
        pattern = pattern.named_children[0] if pattern.named_children else None
    return pattern_names(
        pattern,
        names=frozenset({"identifier"}),
        containers=_PATTERN_CONTAINERS,
        fields=_PATTERN_FIELDS,
    )


def _is_instance_receiver(receiver: Node | None) -> bool:
    """True for a method's first parameter, e.g. ``self`` or ``cls``, used in
    that method's own body (lambdas included, nested functions excluded)."""
    if receiver is None or receiver.type != "identifier":
        return False
    function = receiver.parent
    while function is not None and function.type != "function_definition":
        function = function.parent
    if function is None or not is_class_member(function):
        return False
    decorators = (
        child
        for child in with_decorators(function).children
        if child.type == "decorator"
    )
    if "staticmethod" in decorator_names(decorators):
        return False
    parameters = function.child_by_field_name("parameters")
    if parameters is None or not parameters.named_children:
        return False
    first = next(_names(parameters.named_children[0]), None)
    return first is not None and node_text(first) == node_text(receiver)
