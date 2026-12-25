import pytest
from sqlalchemy import Engine, inspect


@pytest.fixture(scope="session", autouse=True)
def require_analysis_jobs_table(database_engine: Engine) -> None:
    inspector = inspect(database_engine)
    if not inspector.has_table("analysis_jobs"):
        pytest.skip("analysis_jobs table missing; run `alembic upgrade head`")
    columns = {column["name"] for column in inspector.get_columns("analysis_jobs")}
    if "last_dispatched_at" not in columns:
        pytest.skip(
            "analysis_jobs.last_dispatched_at missing; run `alembic upgrade head`"
        )
