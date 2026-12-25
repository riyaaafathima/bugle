import ast
from pathlib import Path

DISPATCHER_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "analysis"
    / "application"
    / "dispatcher.py"
)
START_ANALYSIS_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "analysis"
    / "application"
    / "start_analysis.py"
)
RUN_ANALYSIS_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "analysis"
    / "application"
    / "run_analysis_job.py"
)


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    imported = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported.update(
        node.module.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    return imported


def test_dispatcher_port_does_not_depend_on_celery_or_fastapi() -> None:
    imported = _imported_roots(DISPATCHER_MODULE)

    assert "celery" not in imported
    assert "fastapi" not in imported
    assert "bugle.workers" not in DISPATCHER_MODULE.read_text()


def test_start_analysis_does_not_import_celery_or_the_dispatcher() -> None:
    imported = _imported_roots(START_ANALYSIS_MODULE)
    source = START_ANALYSIS_MODULE.read_text()

    assert "celery" not in imported
    assert "AnalysisJobDispatcher" not in source
    assert "bugle.workers" not in source


def test_run_analysis_job_stays_independent_of_fastapi_and_celery() -> None:
    imported = _imported_roots(RUN_ANALYSIS_MODULE)

    assert "celery" not in imported
    assert "fastapi" not in imported
