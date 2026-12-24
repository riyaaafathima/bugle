import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from bugle.modules.code_intelligence.domain.source import SourcePosition


class RelationshipType(StrEnum):
    CONTAINS = "contains"
    IMPORTS = "imports"
    CALLS = "calls"


class ResolutionStatus(StrEnum):
    RESOLVED = "resolved"
    PARTIALLY_RESOLVED = "partially_resolved"
    """The imported module was found but not the imported member; the target is
    the module."""
    UNRESOLVED = "unresolved"


class UnresolvedReason(StrEnum):
    EXTERNAL_MODULE = "external_module"
    MODULE_NOT_FOUND = "module_not_found"
    MEMBER_NOT_FOUND = "member_not_found"
    AMBIGUOUS = "ambiguous"
    SHADOWED = "shadowed_by_local_binding"
    UNKNOWN_NAME = "unknown_name"
    UNKNOWN_RECEIVER = "unknown_receiver"
    DYNAMIC_CALLEE = "dynamic_callee"
    IMPORT_CYCLE = "import_cycle"


@dataclass(frozen=True, slots=True)
class CodeRelationship:
    """A directed relationship from one symbol to another.

    ``target_id`` is None when the relationship is unresolved; ``metadata`` then
    keeps what was written in the source (e.g. ``callee``, ``import_source``)
    and the ``reason``. ``start`` and ``end`` locate the relationship in
    ``path``: the contained symbol, the import binding, or the call expression.
    """

    id: str
    type: RelationshipType
    source_id: str
    target_id: str | None
    path: str
    start: SourcePosition
    end: SourcePosition
    status: ResolutionStatus
    metadata: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


def relationship_id(
    relationship_type: RelationshipType, source_id: str, key: str, occurrence: int
) -> str:
    """Derive an ID from the source symbol and what the relationship points at.

    ``key`` identifies the target as written (a symbol ID or call expression);
    ``occurrence`` counts repeats of the same key from the same source.
    """
    parts = (relationship_type, source_id, key, str(occurrence))
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]
