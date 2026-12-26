from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)

from bugle.infrastructure.database import Base
from bugle.modules.analysis.infrastructure import (
    OUTBOX_JOB_UNIQUE,
    OUTBOX_LAST_ERROR_MAX_LENGTH,
    OUTBOX_UNPUBLISHED_INDEX,
    AnalysisJobOutboxModel,
)

table = AnalysisJobOutboxModel.__table__


def test_maps_to_analysis_job_outbox_table_on_shared_metadata() -> None:
    assert AnalysisJobOutboxModel.__tablename__ == "analysis_job_outbox"
    assert Base.metadata.tables["analysis_job_outbox"] is table


def test_has_expected_columns_and_nullability() -> None:
    required = {"id", "analysis_job_id", "created_at", "attempts"}
    optional = {"published_at", "next_attempt_at", "last_error"}

    assert set(table.columns.keys()) == required | optional
    for name in required:
        assert table.c[name].nullable is False, name
    for name in optional:
        assert table.c[name].nullable is True, name


def test_id_is_uuid_primary_key() -> None:
    assert [column.name for column in table.primary_key.columns] == ["id"]
    assert isinstance(table.c.id.type, Uuid)
    assert isinstance(table.c.analysis_job_id.type, Uuid)


def test_timestamps_are_timezone_aware() -> None:
    for name in ("created_at", "published_at", "next_attempt_at"):
        column_type = table.c[name].type
        assert isinstance(column_type, DateTime)
        assert column_type.timezone is True, name


def test_attempts_and_last_error_follow_project_bounds() -> None:
    assert isinstance(table.c.attempts.type, Integer)
    assert table.c.attempts.server_default is not None
    assert isinstance(table.c.last_error.type, String)
    assert table.c.last_error.type.length == OUTBOX_LAST_ERROR_MAX_LENGTH


def test_analysis_job_foreign_key_cascades_on_delete() -> None:
    (foreign_key,) = table.c.analysis_job_id.foreign_keys

    assert foreign_key.target_fullname == "analysis_jobs.id"
    assert foreign_key.ondelete == "CASCADE"
    assert (
        foreign_key.constraint.name
        == "fk_analysis_job_outbox_analysis_job_id_analysis_jobs"
    )


def test_declares_unique_job_and_non_negative_attempts() -> None:
    unique = {
        constraint.name: constraint
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    checks = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert list(unique[OUTBOX_JOB_UNIQUE].columns.keys()) == ["analysis_job_id"]
    assert "ck_analysis_job_outbox_attempts_non_negative" in checks


def test_declares_partial_unpublished_index() -> None:
    indexes = {index.name: index for index in table.indexes}

    unpublished = indexes[OUTBOX_UNPUBLISHED_INDEX]
    assert unpublished.unique is False
    assert [column.name for column in unpublished.columns] == [
        "next_attempt_at",
        "created_at",
        "id",
    ]
    assert str(unpublished.dialect_options["postgresql"]["where"]) == (
        "published_at IS NULL"
    )
