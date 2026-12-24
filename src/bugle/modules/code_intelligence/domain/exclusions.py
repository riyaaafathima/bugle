from dataclasses import dataclass

VCS_DIRECTORIES = frozenset({".git", ".hg", ".svn"})
DEPENDENCY_DIRECTORIES = frozenset(
    {"node_modules", "bower_components", ".venv", "venv", ".eggs"}
)
BUILD_OUTPUT_DIRECTORIES = frozenset(
    {"build", "dist", "target", ".next", ".nuxt", ".svelte-kit", ".gradle"}
)
CACHE_DIRECTORIES = frozenset(
    {
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".cache",
        ".parcel-cache",
        ".turbo",
        "coverage",
        "htmlcov",
    }
)
DEFAULT_EXCLUDED_DIRECTORY_NAMES = (
    VCS_DIRECTORIES
    | DEPENDENCY_DIRECTORIES
    | BUILD_OUTPUT_DIRECTORIES
    | CACHE_DIRECTORIES
)
DEFAULT_EXCLUDED_DIRECTORY_SUFFIXES = (".egg-info",)


@dataclass(frozen=True, slots=True)
class ExclusionRules:
    """Which directories are never descended into.

    Rules apply to directories only, matched exactly and case-sensitively on
    the directory's own name. Files are never excluded by name; they are only
    skipped for being binary, too large, or not regular files.
    """

    directory_names: frozenset[str] = DEFAULT_EXCLUDED_DIRECTORY_NAMES
    directory_suffixes: tuple[str, ...] = DEFAULT_EXCLUDED_DIRECTORY_SUFFIXES

    def excludes_directory(self, name: str) -> bool:
        return name in self.directory_names or name.endswith(self.directory_suffixes)
