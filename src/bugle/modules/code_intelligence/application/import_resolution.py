import posixpath
from dataclasses import dataclass
from pathlib import PurePosixPath

from bugle.modules.code_intelligence.application.symbol_index import SymbolIndex
from bugle.modules.code_intelligence.domain import (
    Language,
    ResolutionStatus,
    Symbol,
    SymbolKind,
    UnresolvedReason,
)

MODULE_MEMBER_KINDS = frozenset(
    {SymbolKind.CLASS, SymbolKind.INTERFACE, SymbolKind.FUNCTION, SymbolKind.IMPORT}
)
_SCRIPT_EXTENSIONS = frozenset(
    {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
)


@dataclass(frozen=True, slots=True)
class Resolution:
    status: ResolutionStatus
    target: Symbol | None = None
    reason: UnresolvedReason | None = None


def resolved(target: Symbol) -> Resolution:
    return Resolution(ResolutionStatus.RESOLVED, target)


def unresolved(reason: UnresolvedReason) -> Resolution:
    return Resolution(ResolutionStatus.UNRESOLVED, reason=reason)


def without_partial_target(resolution: Resolution) -> Resolution:
    """An import that only reached its module does not identify a member."""
    if resolution.status is not ResolutionStatus.PARTIALLY_RESOLVED:
        return resolution
    return unresolved(resolution.reason or UnresolvedReason.MEMBER_NOT_FOUND)


@dataclass(frozen=True, slots=True)
class ModuleReference:
    """Repository module names an import specifier may refer to."""

    candidates: tuple[str, ...]
    is_relative: bool


def python_module_reference(importer: Symbol, source: str) -> ModuleReference:
    """``importer`` is the importing file's module symbol."""
    if not source.startswith("."):
        return ModuleReference((source, f"src.{source}"), is_relative=False)
    level = len(source) - len(source.lstrip("."))
    package = importer.qualified_name.split(".")
    if PurePosixPath(importer.path).stem != "__init__":
        package = package[:-1]
    if level - 1 > len(package):
        return ModuleReference((), is_relative=True)
    remainder = source[level:]
    parts = package[: len(package) - (level - 1)]
    if remainder:
        parts = [*parts, *remainder.split(".")]
    return ModuleReference((".".join(parts),) if parts else (), is_relative=True)


def ecmascript_module_reference(importer: Symbol, source: str) -> ModuleReference:
    """Relative specifiers map to paths without an extension, or a directory index;
    bare specifiers such as ``react`` are packages outside the repository."""
    if not source.startswith(("./", "../")):
        return ModuleReference((), is_relative=False)
    joined = posixpath.normpath(
        posixpath.join(posixpath.dirname(importer.path), source)
    )
    if joined == ".." or joined.startswith("../"):
        return ModuleReference((), is_relative=True)
    target = PurePosixPath(joined)
    if target.suffix in _SCRIPT_EXTENSIONS:
        return ModuleReference((target.with_suffix("").as_posix(),), is_relative=True)
    directory_index = "index" if joined == "." else f"{joined}/index"
    return ModuleReference((joined, directory_index), is_relative=True)


def module_reference(importer: Symbol, source: str) -> ModuleReference:
    if importer.language is Language.PYTHON:
        return python_module_reference(importer, source)
    return ecmascript_module_reference(importer, source)


class ImportResolver:
    """Resolves import symbols to repository modules or their members.

    Re-exports are followed: a member that is itself an import is resolved in
    turn, with cycles reported rather than followed.
    """

    def __init__(self, index: SymbolIndex) -> None:
        self._index = index
        self._resolutions: dict[str, Resolution] = {}
        self._in_progress: set[str] = set()

    def resolve(self, import_symbol: Symbol) -> Resolution:
        cached = self._resolutions.get(import_symbol.id)
        if cached is not None:
            return cached
        if import_symbol.id in self._in_progress:
            return unresolved(UnresolvedReason.IMPORT_CYCLE)
        self._in_progress.add(import_symbol.id)
        try:
            resolution = self._resolve(import_symbol)
        finally:
            self._in_progress.discard(import_symbol.id)
        self._resolutions[import_symbol.id] = resolution
        return resolution

    def resolve_member(self, module: Symbol, name: str) -> Resolution:
        """A top-level declaration of ``module``, following re-exports."""
        candidates = self._index.children_named(module, name, MODULE_MEMBER_KINDS)
        if not candidates:
            return unresolved(UnresolvedReason.MEMBER_NOT_FOUND)
        if len(candidates) > 1:
            return unresolved(UnresolvedReason.AMBIGUOUS)
        member = candidates[0]
        if member.kind is not SymbolKind.IMPORT:
            return resolved(member)
        return without_partial_target(self.resolve(member))

    def _resolve(self, import_symbol: Symbol) -> Resolution:
        importer = self._index.module_for(import_symbol.path)
        if importer is None or import_symbol.import_source is None:
            return unresolved(UnresolvedReason.MODULE_NOT_FOUND)
        reference = module_reference(importer, import_symbol.import_source)
        modules = self._modules(import_symbol.language, reference.candidates)
        if not modules:
            reason = (
                UnresolvedReason.MODULE_NOT_FOUND
                if reference.is_relative
                else UnresolvedReason.EXTERNAL_MODULE
            )
            return unresolved(reason)
        if len(modules) > 1:
            return unresolved(UnresolvedReason.AMBIGUOUS)
        module = modules[0]
        member = import_symbol.imported_name
        if member is None or member == "*":
            return resolved(module)
        return self._resolve_imported_member(import_symbol.language, module, member)

    def _resolve_imported_member(
        self, language: Language, module: Symbol, member: str
    ) -> Resolution:
        resolution = self.resolve_member(module, member)
        if resolution.status is ResolutionStatus.RESOLVED:
            return resolution
        if language is Language.PYTHON:
            submodules = self._index.modules_named(
                language, f"{module.qualified_name}.{member}"
            )
            if len(submodules) == 1:
                return resolved(submodules[0])
        return Resolution(
            ResolutionStatus.PARTIALLY_RESOLVED,
            target=module,
            reason=resolution.reason,
        )

    def _modules(self, language: Language, candidates: tuple[str, ...]) -> list[Symbol]:
        for candidate in candidates:
            modules = self._index.modules_named(language, candidate)
            if modules:
                return modules
        return []
