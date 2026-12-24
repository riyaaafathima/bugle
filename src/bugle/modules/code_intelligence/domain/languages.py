from enum import StrEnum
from pathlib import PurePosixPath
from types import MappingProxyType


class Language(StrEnum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    JAVA = "java"
    C = "c"
    CPP = "cpp"
    GO = "go"
    RUST = "rust"
    PHP = "php"
    RUBY = "ruby"
    HTML = "html"
    CSS = "css"
    JSON = "json"
    YAML = "yaml"
    SQL = "sql"
    MARKDOWN = "markdown"


_LANGUAGE_EXTENSIONS: dict[Language, tuple[str, ...]] = {
    Language.PYTHON: (".py", ".pyi", ".pyw"),
    Language.JAVASCRIPT: (".js", ".mjs", ".cjs", ".jsx"),
    Language.TYPESCRIPT: (".ts", ".mts", ".cts", ".tsx"),
    Language.JAVA: (".java",),
    Language.C: (".c",),
    Language.CPP: (".cc", ".cpp", ".cxx", ".c++", ".hh", ".hpp", ".hxx", ".h++"),
    Language.GO: (".go",),
    Language.RUST: (".rs",),
    Language.PHP: (".php",),
    Language.RUBY: (".rb",),
    Language.HTML: (".html", ".htm"),
    Language.CSS: (".css",),
    Language.JSON: (".json",),
    Language.YAML: (".yaml", ".yml"),
    Language.SQL: (".sql",),
    Language.MARKDOWN: (".md", ".markdown"),
}

# Only unambiguous extensions are listed. ``.h`` is deliberately absent because
# it is shared by C, C++ and Objective-C, so it is reported as unknown.
EXTENSION_LANGUAGES: MappingProxyType[str, Language] = MappingProxyType(
    {
        extension: language
        for language, extensions in _LANGUAGE_EXTENSIONS.items()
        for extension in extensions
    }
)


def file_extension(path: str) -> str | None:
    """Return the final suffix of a relative path, lowercased, e.g. ``.py``."""
    suffix = PurePosixPath(path).suffix.lower()
    return suffix or None


def detect_language(path: str) -> Language | None:
    """Return the language for a path's extension, or None if not known for sure."""
    extension = file_extension(path)
    return EXTENSION_LANGUAGES.get(extension) if extension is not None else None
