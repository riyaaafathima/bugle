import hashlib
from dataclasses import dataclass
from enum import StrEnum

from bugle.modules.code_intelligence.domain.languages import Language
from bugle.modules.code_intelligence.domain.source import SourcePosition


class SymbolKind(StrEnum):
    MODULE = "module"
    CLASS = "class"
    INTERFACE = "interface"
    FUNCTION = "function"
    METHOD = "method"
    IMPORT = "import"


@dataclass(frozen=True, slots=True)
class Symbol:
    """A named declaration in a source file.

    Every symbol except a file's module has a ``parent_id``. ``qualified_name``
    joins the module name and enclosing symbol names with dots. For imports,
    ``name`` is the local binding, ``import_source`` the module specifier as
    written, and ``imported_name`` the imported member: ``None`` for a whole
    module, ``"*"`` for a namespace or wildcard, ``"default"`` for a JavaScript
    default import.
    """

    id: str
    name: str
    kind: SymbolKind
    language: Language
    path: str
    qualified_name: str
    start: SourcePosition
    end: SourcePosition
    parent_id: str | None
    is_async: bool = False
    decorators: tuple[str, ...] = ()
    import_source: str | None = None
    imported_name: str | None = None


def symbol_id(path: str, kind: SymbolKind, qualified_name: str, occurrence: int) -> str:
    """Derive an ID that survives unrelated edits, since positions are not part of it.

    ``occurrence`` distinguishes declarations sharing a kind and qualified name
    in one file, such as a redefined function, counting from zero in source order.
    """
    key = "\x1f".join((path, kind, qualified_name, str(occurrence)))
    return hashlib.sha256(key.encode()).hexdigest()[:32]
