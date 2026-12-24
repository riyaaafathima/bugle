import pytest
from sqlalchemy import Engine, inspect


@pytest.fixture(scope="session", autouse=True)
def require_code_graphs_table(database_engine: Engine) -> None:
    if not inspect(database_engine).has_table("code_graphs"):
        pytest.skip("code_graphs table missing; run `alembic upgrade head`")
