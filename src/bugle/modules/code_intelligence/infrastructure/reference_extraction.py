from collections.abc import Iterable, Iterator
from typing import Protocol

from tree_sitter import Node

from bugle.modules.code_intelligence.application import (
    CallSite,
    LocalBinding,
    ParsedFile,
    SourceReferences,
)
from bugle.modules.code_intelligence.infrastructure.symbol_extraction import (
    node_text,
    source_position,
)

MAX_CALLEE_LENGTH = 200
"""Callee text is kept for unresolved calls; long callees, such as inline
lambdas, are truncated."""


class ReferenceRules(Protocol):
    """Language-specific knowledge of call expressions and binding sites."""

    def call_site(self, node: Node) -> CallSite | None: ...

    def binding_names(self, node: Node) -> Iterable[Node]:
        """Identifier nodes that ``node`` binds as local names, if any."""
        ...


class TreeSitterReferenceExtractor:
    """Collects call sites and local bindings in source order.

    The walk is iterative and includes ERROR subtrees, so calls that survive
    error recovery are still reported.
    """

    def __init__(self, rules: ReferenceRules) -> None:
        self._rules = rules

    def extract(self, parsed: ParsedFile) -> SourceReferences:
        calls: list[CallSite] = []
        bindings: list[LocalBinding] = []
        for node in _preorder(parsed.root_node):
            call = self._rules.call_site(node)
            if call is not None:
                calls.append(call)
            bindings.extend(
                LocalBinding(
                    name=node_text(name), start=source_position(name.start_point)
                )
                for name in self._rules.binding_names(node)
            )
        return SourceReferences(calls=tuple(calls), bindings=tuple(bindings))


def call_site(
    call: Node,
    callee: Node,
    *,
    name: Node | None,
    receiver: Node | None,
    receiver_is_instance: bool = False,
    is_constructor_call: bool = False,
) -> CallSite | None:
    """Build a call site, skipping callees that error recovery left empty."""
    if callee.is_missing or (name is not None and name.is_missing):
        return None
    return CallSite(
        callee=node_text(callee)[:MAX_CALLEE_LENGTH],
        name=node_text(name) if name is not None else None,
        receiver=node_text(receiver) if receiver is not None else None,
        receiver_is_instance=receiver_is_instance,
        is_constructor_call=is_constructor_call,
        start=source_position(call.start_point),
        end=source_position(call.end_point),
    )


def pattern_names(
    pattern: Node | None,
    *,
    names: frozenset[str],
    containers: frozenset[str],
    fields: dict[str, str],
) -> Iterator[Node]:
    """Identifiers bound by a destructuring pattern.

    ``names`` are identifier node types, ``containers`` nodes whose named
    children are all patterns, and ``fields`` maps a node type to the field
    holding its pattern, e.g. a default parameter's ``name``.
    """
    pending = [pattern] if pattern is not None else []
    while pending:
        node = pending.pop()
        if node.type in names:
            if not node.is_missing:
                yield node
        elif node.type in containers:
            pending.extend(reversed(node.named_children))
        elif node.type in fields:
            child = node.child_by_field_name(fields[node.type])
            if child is not None:
                pending.append(child)


def _preorder(root: Node) -> Iterator[Node]:
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(node.named_children))
