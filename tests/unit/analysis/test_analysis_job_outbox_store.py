import ast
from pathlib import Path

OUTBOX_STORE_MODULE = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "bugle"
    / "modules"
    / "analysis"
    / "application"
    / "analysis_job_outbox_store.py"
)


def test_outbox_store_port_does_not_depend_on_sqlalchemy() -> None:
    source = OUTBOX_STORE_MODULE.read_text()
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
    assert "Session" not in source
    assert "add_pending" in source
