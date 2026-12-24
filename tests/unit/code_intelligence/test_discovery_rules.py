import pytest

from bugle.modules.code_intelligence.domain import (
    BINARY_SNIFF_BYTES,
    DEFAULT_EXCLUDED_DIRECTORY_NAMES,
    DiscoveredFile,
    DiscoveryResult,
    ExclusionRules,
    Language,
    SkipReason,
    detect_language,
    file_extension,
    looks_binary,
)


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("app/main.py", Language.PYTHON),
        ("stubs/types.pyi", Language.PYTHON),
        ("web/app.js", Language.JAVASCRIPT),
        ("web/app.mjs", Language.JAVASCRIPT),
        ("web/app.cjs", Language.JAVASCRIPT),
        ("web/Button.jsx", Language.JAVASCRIPT),
        ("web/app.ts", Language.TYPESCRIPT),
        ("web/Button.tsx", Language.TYPESCRIPT),
        ("types/index.d.ts", Language.TYPESCRIPT),
        ("src/main/java/App.java", Language.JAVA),
        ("native/lib.c", Language.C),
        ("native/engine.cpp", Language.CPP),
        ("native/engine.cc", Language.CPP),
        ("native/engine.hpp", Language.CPP),
        ("cmd/server/main.go", Language.GO),
        ("crates/core/src/lib.rs", Language.RUST),
        ("public/index.php", Language.PHP),
        ("lib/tasks.rb", Language.RUBY),
        ("web/index.html", Language.HTML),
        ("web/index.htm", Language.HTML),
        ("web/site.css", Language.CSS),
        ("package.json", Language.JSON),
        ("config/app.yaml", Language.YAML),
        ("config/app.yml", Language.YAML),
        ("db/schema.sql", Language.SQL),
        ("README.md", Language.MARKDOWN),
        ("docs/guide.markdown", Language.MARKDOWN),
        ("LEGACY/MAIN.PY", Language.PYTHON),
    ],
)
def test_detects_supported_languages_by_extension(
    path: str, language: Language
) -> None:
    assert detect_language(path) is language


@pytest.mark.parametrize(
    "path",
    [
        "native/lib.h",
        "pyproject.toml",
        "Makefile",
        "Dockerfile",
        ".gitignore",
        "scripts/build",
        "notes.txt",
        "app.kt",
        "archive.tar.gz",
    ],
)
def test_unknown_or_ambiguous_files_have_no_language(path: str) -> None:
    assert detect_language(path) is None


@pytest.mark.parametrize(
    ("path", "extension"),
    [
        ("README.MD", ".md"),
        ("types/index.d.ts", ".ts"),
        ("archive.tar.gz", ".gz"),
        ("Makefile", None),
        (".gitignore", None),
        ("src/.config/settings", None),
    ],
)
def test_extension_is_final_lowercased_suffix(path: str, extension: str | None) -> None:
    assert file_extension(path) == extension


@pytest.mark.parametrize(
    "name",
    [
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "build",
        "dist",
        "target",
        ".pytest_cache",
        ".mypy_cache",
        "coverage",
        "bugle.egg-info",
    ],
)
def test_default_rules_exclude_generated_directories(name: str) -> None:
    assert ExclusionRules().excludes_directory(name)


@pytest.mark.parametrize(
    "name", ["src", "builder", "build-tools", "Build", "distribution", "lib", "vendor"]
)
def test_default_rules_keep_source_like_directories(name: str) -> None:
    assert not ExclusionRules().excludes_directory(name)


def test_rules_are_configurable() -> None:
    rules = ExclusionRules(
        directory_names=frozenset({"generated"}), directory_suffixes=()
    )

    assert rules.excludes_directory("generated")
    assert not rules.excludes_directory("node_modules")
    assert "node_modules" in DEFAULT_EXCLUDED_DIRECTORY_NAMES


@pytest.mark.parametrize(
    ("sample", "binary"),
    [
        (b"", False),
        (b"print('hello')\n", False),
        ("naïve café ✓\n".encode(), False),
        (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", True),
        ("text".encode("utf-16"), True),
    ],
)
def test_binary_detection_uses_nul_bytes(sample: bytes, binary: bool) -> None:
    assert looks_binary(sample) is binary
    assert BINARY_SNIFF_BYTES == 8000


def test_result_aggregates() -> None:
    result = DiscoveryResult(
        files=(
            DiscoveredFile(
                path="a.py", size_bytes=3, extension=".py", language=Language.PYTHON
            ),
            DiscoveredFile(
                path="b.py", size_bytes=4, extension=".py", language=Language.PYTHON
            ),
            DiscoveredFile(
                path="c.go", size_bytes=5, extension=".go", language=Language.GO
            ),
            DiscoveredFile(
                path="Makefile", size_bytes=6, extension=None, language=None
            ),
        ),
        skipped=(),
        skipped_counts={SkipReason.BINARY: 2},
        truncated=False,
    )

    assert result.total_files == 4
    assert result.total_bytes == 18
    assert dict(result.language_counts) == {Language.GO: 1, Language.PYTHON: 2}
    assert result.unknown_language_count == 1
