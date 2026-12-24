import inspect
import os
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from uuid import uuid4

import pytest

from bugle.modules.code_intelligence.application import (
    FileDiscovery,
    FileDiscoveryError,
    FileDiscoveryOptions,
)
from bugle.modules.code_intelligence.application import file_discovery as module
from bugle.modules.code_intelligence.domain import (
    BINARY_SNIFF_BYTES,
    DiscoveryResult,
    ExclusionRules,
    Language,
    SkippedPath,
    SkipReason,
    detect_language,
)
from bugle.modules.repository.infrastructure import (
    TemporaryRepositoryWorkspace,
    TemporaryWorkspaceFactory,
)

PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10"

SOURCE_FILES: dict[str, str | bytes] = {
    "README.md": "# Payments\n",
    "NOTES.MD": "upper-case extension\n",
    "pyproject.toml": "[project]\nname = 'payments'\n",
    "Makefile": "test:\n\tpytest\n",
    ".gitignore": "node_modules/\n",
    ".github/workflows/ci.yml": "on: push\n",
    "scripts/build": "#!/bin/sh\nmake\n",
    "build.py": "print('build helper')\n",
    "src/app/__init__.py": "",
    "src/app/main.py": "from app.models import Payment\n",
    "src/app/models.py": "class Payment:\n    pass\n",
    "src/builder/factory.py": "def make():\n    return 1\n",
    "src/main/java/App.java": "class App {}\n",
    "web/index.html": "<!doctype html>\n",
    "web/styles/site.css": "body { margin: 0 }\n",
    "web/src/app.tsx": "export const App = () => null\n",
    "web/src/util.js": "export const add = (a, b) => a + b\n",
    "web/package.json": '{"name": "web"}\n',
    "cmd/server/main.go": "package main\n",
    "native/lib.c": "int add(int a, int b) { return a + b; }\n",
    "native/lib.h": "int add(int a, int b);\n",
    "native/engine.cpp": "int main() {}\n",
    "crates/core/src/lib.rs": "pub fn run() {}\n",
    "public/index.php": "<?php echo 'hi';\n",
    "lib/tasks.rb": "puts 'hi'\n",
    "db/schema.sql": "CREATE TABLE payments (id int);\n",
    "config/app.yaml": "debug: false\n",
    "docs/guide.markdown": "Guide\n",
    "docs/naïve café.md": "unicode name\n",
}

EXCLUDED_FILES: dict[str, str | bytes] = {
    ".git/HEAD": "ref: refs/heads/main\n",
    ".git/objects/pack/pack-1.pack": b"PACK\x00\x00\x00\x02",
    "node_modules/left-pad/index.js": "module.exports = 1\n",
    "web/node_modules/react/index.js": "module.exports = 1\n",
    ".venv/lib/python3.12/site.py": "import os\n",
    "venv/bin/activate": "export VIRTUAL_ENV\n",
    "src/app/__pycache__/main.cpython-312.pyc": b"\x00\x00compiled",
    "build/lib/app.py": "generated\n",
    "dist/bundle.js": "generated\n",
    "crates/core/target/debug/app.d": "generated\n",
    ".pytest_cache/v/cache/lastfailed": "{}\n",
    ".mypy_cache/3.12/app.json": "{}\n",
    "coverage/lcov.info": "TN:\n",
    "payments.egg-info/PKG-INFO": "Name: payments\n",
}

EXCLUDED_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".venv",
    "build",
    "coverage",
    "crates/core/target",
    "dist",
    "node_modules",
    "payments.egg-info",
    "src/app/__pycache__",
    "venv",
    "web/node_modules",
}


def write_files(root: Path, files: dict[str, str | bytes]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")


@pytest.fixture
def workspace(tmp_path: Path) -> Iterator[TemporaryRepositoryWorkspace]:
    with TemporaryWorkspaceFactory(root=tmp_path / "workspaces").create() as created:
        yield created


@pytest.fixture
def repository(workspace: TemporaryRepositoryWorkspace) -> TemporaryRepositoryWorkspace:
    write_files(workspace.path, SOURCE_FILES)
    write_files(workspace.path, EXCLUDED_FILES)
    write_files(workspace.path, {"assets/logo.png": PNG_HEADER})
    return workspace


def discover(
    workspace: TemporaryRepositoryWorkspace, **options: object
) -> DiscoveryResult:
    return FileDiscovery(FileDiscoveryOptions(**options)).discover(workspace)


def paths(result: DiscoveryResult) -> list[str]:
    return [file.path for file in result.files]


def skipped(result: DiscoveryResult, reason: SkipReason) -> set[str]:
    return {entry.path for entry in result.skipped if entry.reason is reason}


def assert_relative(relative: str) -> None:
    pure = PurePosixPath(relative)
    assert not pure.is_absolute()
    assert ".." not in pure.parts
    assert "\\" not in relative


def assert_contained(root: Path, relative: str) -> None:
    assert_relative(relative)
    assert (root / relative).resolve(strict=True).is_relative_to(root.resolve())


class TestFixtureRepository:
    def test_discovers_nested_source_files_with_relative_paths(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        assert paths(result) == sorted(SOURCE_FILES)
        assert result.total_files == len(SOURCE_FILES)
        assert result.truncated is False
        for file in result.files:
            assert_contained(repository.path, file.path)
            assert (repository.path / file.path).is_file()

    def test_records_size_extension_and_language(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        for file in result.files:
            content = SOURCE_FILES[file.path]
            expected_size = len(
                content if isinstance(content, bytes) else content.encode()
            )
            assert file.size_bytes == expected_size
            assert file.language is detect_language(file.path)
        by_path = {file.path: file for file in result.files}
        assert by_path["src/app/main.py"].extension == ".py"
        assert by_path["src/app/main.py"].language is Language.PYTHON
        assert by_path["NOTES.MD"].extension == ".md"
        assert by_path["NOTES.MD"].language is Language.MARKDOWN
        assert by_path["src/app/__init__.py"].size_bytes == 0
        assert result.total_bytes == sum(f.size_bytes for f in result.files)

    def test_language_distribution(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        assert dict(result.language_counts) == {
            Language.C: 1,
            Language.CPP: 1,
            Language.CSS: 1,
            Language.GO: 1,
            Language.HTML: 1,
            Language.JAVA: 1,
            Language.JAVASCRIPT: 1,
            Language.JSON: 1,
            Language.MARKDOWN: 4,
            Language.PHP: 1,
            Language.PYTHON: 5,
            Language.RUBY: 1,
            Language.RUST: 1,
            Language.TYPESCRIPT: 1,
            Language.YAML: 2,
            Language.SQL: 1,
        }

    def test_unknown_files_are_kept_without_guessing(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        unknown = {f.path: f.extension for f in result.files if f.language is None}
        assert unknown == {
            ".gitignore": None,
            "Makefile": None,
            "native/lib.h": ".h",
            "pyproject.toml": ".toml",
            "scripts/build": None,
        }
        assert result.unknown_language_count == 5

    def test_excluded_directories_are_reported_and_not_descended(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        assert skipped(result, SkipReason.EXCLUDED_DIRECTORY) == EXCLUDED_DIRECTORIES
        assert result.skipped_counts[SkipReason.EXCLUDED_DIRECTORY] == len(
            EXCLUDED_DIRECTORIES
        )
        for file in result.files:
            assert not any(
                file.path == d or file.path.startswith(f"{d}/")
                for d in EXCLUDED_DIRECTORIES
            )

    def test_files_named_like_excluded_directories_are_kept(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        assert {"build.py", "scripts/build", "src/builder/factory.py"} <= set(
            paths(result)
        )

    def test_exclusion_rules_are_configurable(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        rules = ExclusionRules(
            directory_names=frozenset({".git"}), directory_suffixes=()
        )

        result = discover(repository, exclusions=rules)

        assert "node_modules/left-pad/index.js" in paths(result)
        assert "dist/bundle.js" in paths(result)
        assert skipped(result, SkipReason.EXCLUDED_DIRECTORY) == {".git"}

    def test_binary_files_are_skipped(
        self, repository: TemporaryRepositoryWorkspace
    ) -> None:
        result = discover(repository)

        assert skipped(result, SkipReason.BINARY) == {"assets/logo.png"}


class TestSizeAndContent:
    def test_files_over_the_size_limit_are_skipped(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(
            workspace.path,
            {"at_limit.py": "x" * 100, "over_limit.py": "x" * 101, "small.py": "x"},
        )

        result = discover(workspace, max_file_size_bytes=100)

        assert paths(result) == ["at_limit.py", "small.py"]
        assert result.skipped == (
            SkippedPath(path="over_limit.py", reason=SkipReason.TOO_LARGE),
        )

    def test_only_the_start_of_a_file_is_read(
        self, workspace: TemporaryRepositoryWorkspace, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_files(workspace.path, {"big.sql": "SELECT 1;\n" * 500_000})
        requested: list[int] = []
        real_read = os.read

        def recording_read(fd: int, size: int) -> bytes:
            requested.append(size)
            return real_read(fd, size)

        monkeypatch.setattr(module.os, "read", recording_read)

        result = discover(workspace, max_file_size_bytes=10 * 1024 * 1024)

        assert paths(result) == ["big.sql"]
        assert result.files[0].size_bytes == 5_000_000
        assert requested == [BINARY_SNIFF_BYTES]

    def test_binary_detection_ignores_file_extension(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(
            workspace.path,
            {
                "disguised.py": b"\x7fELF\x02\x01\x01\x00\x00",
                "unicode.py": "name = 'café ✓'\n",
                "utf16.txt": "hello".encode("utf-16"),
            },
        )

        result = discover(workspace)

        assert paths(result) == ["unicode.py"]
        assert skipped(result, SkipReason.BINARY) == {"disguised.py", "utf16.txt"}

    def test_nul_after_the_sniffed_prefix_is_not_detected(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(
            workspace.path,
            {"late_nul.txt": b"a" * BINARY_SNIFF_BYTES + b"\x00"},
        )

        assert paths(discover(workspace)) == ["late_nul.txt"]


class TestSymlinksAndEscaping:
    @pytest.fixture
    def outside(self, tmp_path: Path) -> Path:
        outside = tmp_path / "outside"
        write_files(outside, {"secret.py": "TOKEN = 'secret'\n", "pkg/mod.py": "x\n"})
        return outside

    def test_symlinks_are_reported_and_never_followed(
        self, workspace: TemporaryRepositoryWorkspace, outside: Path
    ) -> None:
        root = workspace.path
        write_files(root, {"src/real.py": "x = 1\n"})
        (root / "linked_outside_dir").symlink_to(outside, target_is_directory=True)
        (root / "linked_outside_file.py").symlink_to(outside / "secret.py")
        (root / "linked_inside_dir").symlink_to(root / "src", target_is_directory=True)
        (root / "src" / "parent_loop").symlink_to(root, target_is_directory=True)
        (root / "broken.py").symlink_to(root / "missing.py")

        result = discover(workspace)

        assert paths(result) == ["src/real.py"]
        assert skipped(result, SkipReason.SYMLINK) == {
            "broken.py",
            "linked_inside_dir",
            "linked_outside_dir",
            "linked_outside_file.py",
            "src/parent_loop",
        }

    def test_symlinked_root_is_rejected(self, tmp_path: Path, outside: Path) -> None:
        link = tmp_path / "link"
        link.symlink_to(outside, target_is_directory=True)
        workspace = TemporaryRepositoryWorkspace(workspace_id=uuid4(), path=link)

        with pytest.raises(FileDiscoveryError) as exc_info:
            FileDiscovery().discover(workspace)

        assert str(tmp_path) not in str(exc_info.value)

    def test_missing_root_is_rejected(self, tmp_path: Path) -> None:
        workspace = TemporaryRepositoryWorkspace(
            workspace_id=uuid4(), path=tmp_path / "gone"
        )

        with pytest.raises(FileDiscoveryError):
            FileDiscovery().discover(workspace)

    def test_entries_swapped_for_symlinks_during_the_walk_are_not_followed(
        self, workspace: TemporaryRepositoryWorkspace, outside: Path
    ) -> None:
        root = workspace.path
        write_files(
            root,
            {"a_first.py": "x\n", "b_dir/inner.py": "x\n", "c_file.py": "x\n"},
        )

        def swap_on_first_call(path: str) -> Language | None:
            if path == "a_first.py":
                shutil.rmtree(root / "b_dir")
                (root / "b_dir").symlink_to(outside / "pkg", target_is_directory=True)
                (root / "c_file.py").unlink()
                (root / "c_file.py").symlink_to(outside / "secret.py")
            return detect_language(path)

        result = FileDiscovery(language_detector=swap_on_first_call).discover(workspace)

        assert paths(result) == ["a_first.py"]
        assert skipped(result, SkipReason.SYMLINK) == {"b_dir", "c_file.py"}

    def test_no_reported_path_escapes_the_root(
        self, repository: TemporaryRepositoryWorkspace, outside: Path
    ) -> None:
        root = repository.path
        (root / "escape").symlink_to(outside, target_is_directory=True)
        write_files(root, {"...": "dots\n", "..hidden.py": "x\n", "a/..b/c.py": "x\n"})

        result = discover(repository)

        reported = [f.path for f in result.files] + [s.path for s in result.skipped]
        for relative in reported:
            assert_relative(relative)
        for file in result.files:
            assert_contained(root, file.path)
        assert SkippedPath(path="escape", reason=SkipReason.SYMLINK) in result.skipped
        assert {"...", "..hidden.py", "a/..b/c.py"} <= set(paths(result))
        assert not any("secret" in relative for relative in reported)


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root ignores file permissions",
)
class TestFilesystemErrors:
    def test_unreadable_files_and_directories_are_skipped(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        root = workspace.path
        write_files(
            root,
            {
                "ok.py": "x\n",
                "locked.py": "x\n",
                "private/hidden.py": "x\n",
                "listable/locked_inner.py": "x\n",
            },
        )
        (root / "locked.py").chmod(0)
        (root / "private").chmod(0)
        (root / "listable" / "locked_inner.py").chmod(0)

        result = discover(workspace)

        assert paths(result) == ["ok.py"]
        assert skipped(result, SkipReason.UNREADABLE) == {
            "listable/locked_inner.py",
            "locked.py",
            "private",
        }

    def test_special_files_are_skipped(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {"ok.py": "x\n"})
        os.mkfifo(workspace.path / "pipe.py")

        result = discover(workspace)

        assert paths(result) == ["ok.py"]
        assert skipped(result, SkipReason.NOT_REGULAR_FILE) == {"pipe.py"}


class TestRepositoryShapes:
    def test_empty_repository(self, workspace: TemporaryRepositoryWorkspace) -> None:
        result = discover(workspace)

        assert result.files == ()
        assert result.skipped == ()
        assert result.total_files == 0
        assert result.total_bytes == 0
        assert dict(result.language_counts) == {}
        assert dict(result.skipped_counts) == {}
        assert result.truncated is False

    def test_repository_with_only_git_metadata(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {".git/HEAD": "ref: refs/heads/main\n"})

        result = discover(workspace)

        assert result.files == ()
        assert result.skipped == (
            SkippedPath(path=".git", reason=SkipReason.EXCLUDED_DIRECTORY),
        )

    def test_large_repository_is_fully_discovered(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(
            workspace.path,
            {
                f"pkg_{d:02}/sub_{s}/mod_{f}.py": "x = 1\n"
                for d in range(40)
                for s in range(5)
                for f in range(15)
            },
        )

        result = discover(workspace)

        assert result.total_files == 3000
        assert result.truncated is False
        assert dict(result.language_counts) == {Language.PYTHON: 3000}
        assert paths(result) == sorted(paths(result))

    def test_file_limit_truncates_discovery(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {f"src/mod_{i:03}.py": "x\n" for i in range(50)})

        limited = discover(workspace, max_files=20)
        exact = discover(workspace, max_files=50)

        assert limited.total_files == 20
        assert limited.truncated is True
        assert exact.total_files == 50
        assert exact.truncated is False

    def test_skipped_samples_are_capped_but_counts_are_complete(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        write_files(workspace.path, {f"img_{i:02}.bin": b"\x00" for i in range(20)})

        result = discover(workspace, max_skipped_samples=5)

        assert len(result.skipped) == 5
        assert result.skipped_counts[SkipReason.BINARY] == 20

    def test_nesting_depth_is_not_limited_by_recursion(
        self, workspace: TemporaryRepositoryWorkspace
    ) -> None:
        depth = 300
        deep = workspace.path
        for _ in range(depth):
            deep = deep / "d"
            deep.mkdir()
        (deep / "leaf.py").write_text("x\n", encoding="utf-8")
        original_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(len(inspect.stack()) + 100)
        try:
            result = discover(workspace)
        finally:
            sys.setrecursionlimit(original_limit)

        assert paths(result) == ["/".join(["d"] * depth + ["leaf.py"])]


@pytest.mark.parametrize(
    "options",
    [
        {"max_file_size_bytes": -1},
        {"max_files": 0},
        {"max_skipped_samples": -1},
    ],
)
def test_invalid_options_are_rejected(options: dict[str, int]) -> None:
    with pytest.raises(ValueError):
        FileDiscoveryOptions(**options)
