import ast
from pathlib import Path

from bugle.modules.analysis.application.unit_of_work import AnalysisUnitOfWork

UNIT_OF_WORK_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "analysis"
    / "application"
    / "unit_of_work.py"
)


def test_unit_of_work_exposes_jobs_repositories_graphs_and_outbox() -> None:
    assert {"jobs", "repositories", "graphs", "outbox"} <= set(
        AnalysisUnitOfWork.__annotations__
    ) | {name for name in dir(AnalysisUnitOfWork) if not name.startswith("_")}


def test_unit_of_work_protocol_depends_on_graph_store_port() -> None:
    source = UNIT_OF_WORK_MODULE.read_text()
    tree = ast.parse(source)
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

    assert "sqlalchemy" not in imported
    assert "GraphStore" in source
    assert "AnalysisJobOutboxStore" in source
    assert "SqlAlchemyGraphStore" not in source
    assert "SqlAlchemyAnalysisJobOutboxStore" not in source
    assert "bugle.infrastructure" not in source
