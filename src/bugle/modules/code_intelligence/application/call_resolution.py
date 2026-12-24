from collections.abc import Mapping
from collections.abc import Set as AbstractSet

from bugle.modules.code_intelligence.application.import_resolution import (
    ImportResolver,
    Resolution,
    resolved,
    unresolved,
    without_partial_target,
)
from bugle.modules.code_intelligence.application.references import CallSite
from bugle.modules.code_intelligence.application.symbol_index import SymbolIndex
from bugle.modules.code_intelligence.domain import (
    Symbol,
    SymbolKind,
    UnresolvedReason,
)

_LEXICAL_KINDS = frozenset({SymbolKind.CLASS, SymbolKind.FUNCTION, SymbolKind.IMPORT})
_CLASS_MEMBER_KINDS = frozenset({SymbolKind.METHOD, SymbolKind.CLASS})


class CallResolver:
    """Resolves calls through the caller's lexical scopes only.

    A name resolves when exactly one declaration or import binds it in the
    nearest enclosing scope that binds it at all. A parameter or assignment
    binding the same name there, or several declarations, leaves it unresolved.
    Class bodies are skipped because their members are not lexical names.
    """

    def __init__(
        self,
        index: SymbolIndex,
        imports: ImportResolver,
        local_bindings: Mapping[str, AbstractSet[str]],
    ) -> None:
        self._index = index
        self._imports = imports
        self._local_bindings = local_bindings

    def resolve(self, call: CallSite, caller: Symbol) -> Resolution:
        if call.name is None:
            return unresolved(UnresolvedReason.DYNAMIC_CALLEE)
        if call.receiver_is_instance:
            owner = self._enclosing_class(caller)
            if owner is None:
                return unresolved(UnresolvedReason.UNKNOWN_RECEIVER)
            return self._class_member(owner, call.name)
        if call.receiver is None:
            return self.resolve_name(call.name, caller)
        return self._member_of(self.resolve_name(call.receiver, caller), call.name)

    def resolve_name(self, name: str, caller: Symbol) -> Resolution:
        scope: Symbol | None = caller
        while scope is not None:
            if scope.kind is SymbolKind.CLASS and scope is not caller:
                scope = self._index.parent(scope)
                continue
            if name in self._local_bindings.get(scope.id, ()):
                return unresolved(UnresolvedReason.SHADOWED)
            candidates = self._index.children_named(scope, name, _LEXICAL_KINDS)
            if len(candidates) > 1 or (candidates and scope.kind is SymbolKind.CLASS):
                return unresolved(UnresolvedReason.AMBIGUOUS)
            if candidates:
                return self._binding_target(candidates[0])
            scope = self._index.parent(scope)
        return unresolved(UnresolvedReason.UNKNOWN_NAME)

    def _binding_target(self, symbol: Symbol) -> Resolution:
        if symbol.kind is not SymbolKind.IMPORT:
            return resolved(symbol)
        return without_partial_target(self._imports.resolve(symbol))

    def _member_of(self, receiver: Resolution, name: str) -> Resolution:
        if receiver.target is None:
            reason = (
                receiver.reason
                if receiver.reason is UnresolvedReason.EXTERNAL_MODULE
                else UnresolvedReason.UNKNOWN_RECEIVER
            )
            return unresolved(reason)
        if receiver.target.kind is SymbolKind.MODULE:
            return self._imports.resolve_member(receiver.target, name)
        if receiver.target.kind is SymbolKind.CLASS:
            return self._class_member(receiver.target, name)
        return unresolved(UnresolvedReason.UNKNOWN_RECEIVER)

    def _class_member(self, owner: Symbol, name: str) -> Resolution:
        candidates = self._index.children_named(owner, name, _CLASS_MEMBER_KINDS)
        if not candidates:
            return unresolved(UnresolvedReason.MEMBER_NOT_FOUND)
        if len(candidates) > 1:
            return unresolved(UnresolvedReason.AMBIGUOUS)
        return resolved(candidates[0])

    def _enclosing_class(self, caller: Symbol) -> Symbol | None:
        """The class of the method enclosing ``caller``, through nested functions
        whose receiver the extractor already proved to be that instance."""
        scope: Symbol | None = caller
        while scope is not None and scope.kind is SymbolKind.FUNCTION:
            scope = self._index.parent(scope)
        if scope is None or scope.kind is not SymbolKind.METHOD:
            return None
        owner = self._index.parent(scope)
        return owner if owner is not None and owner.kind is SymbolKind.CLASS else None
