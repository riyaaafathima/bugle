import pytest
from sqlalchemy import Engine, inspect


@pytest.fixture(scope="session", autouse=True)
def require_analysis_jobs_table(database_engine: Engine) -> None:
    if not inspect(database_engine).has_table("analysis_jobs"):
        pytest.skip("analysis_jobs table missing; run `alembic upgrade head`")
