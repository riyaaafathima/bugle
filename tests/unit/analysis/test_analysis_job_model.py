from sqlalchemy import CheckConstraint, DateTime, Enum, Uuid

from bugle.infrastructure.database import Base
from bugle.modules.analysis.domain import AnalysisJobStatus, AnalysisStage
from bugle.modules.analysis.infrastructure import ACTIVE_JOB_INDEX, AnalysisJobModel

table = AnalysisJobModel.__table__


def test_maps_to_analysis_jobs_table_on_shared_metadata() -> None:
    assert AnalysisJobModel.__tablename__ == "analysis_jobs"
    assert Base.metadata.tables["analysis_jobs"] is table


def test_has_expected_columns_and_nullability() -> None:
    required = {"id", "repository_id", "status", "attempt", "created_at"}
    optional = {
        "stage",
        "commit_sha",
        "error_code",
        "error_message",
        "started_at",
        "finished_at",
        "heartbeat_at",
        "last_dispatched_at",
    }

    assert set(table.columns.keys()) == required | optional
    for name in required:
        assert table.c[name].nullable is False, name
    for name in optional:
        assert table.c[name].nullable is True, name


def test_id_is_uuid_primary_key() -> None:
    assert [column.name for column in table.primary_key.columns] == ["id"]
    assert isinstance(table.c.id.type, Uuid)


def test_timestamps_are_timezone_aware() -> None:
    for name in (
        "created_at",
        "started_at",
        "finished_at",
        "heartbeat_at",
        "last_dispatched_at",
    ):
        column_type = table.c[name].type
        assert isinstance(column_type, DateTime)
        assert column_type.timezone is True, name


def test_repository_foreign_key_cascades_on_delete() -> None:
    (foreign_key,) = table.c.repository_id.foreign_keys

    assert foreign_key.target_fullname == "repositories.id"
    assert foreign_key.ondelete == "CASCADE"


def test_status_and_stage_store_domain_enum_values() -> None:
    for column, enum_class in (("status", AnalysisJobStatus), ("stage", AnalysisStage)):
        column_type = table.c[column].type
        assert isinstance(column_type, Enum)
        assert column_type.enum_class is enum_class
        assert column_type.native_enum is False
        assert column_type.create_constraint is True
        assert column_type.enums == [member.value for member in enum_class]


def test_declares_check_constraints() -> None:
    names = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert {
        "ck_analysis_jobs_attempt_non_negative",
        "ck_analysis_jobs_finished_at_matches_status",
        "ck_analysis_jobs_running_has_started",
    } <= names


def test_declares_history_and_partial_unique_active_indexes() -> None:
    indexes = {index.name: index for index in table.indexes}

    history = indexes["ix_analysis_jobs_repository_id_created_at"]
    assert history.unique is False
    assert [str(expr) for expr in history.expressions] == [
        "analysis_jobs.repository_id",
        "analysis_jobs.created_at DESC",
    ]

    active = indexes[ACTIVE_JOB_INDEX]
    assert active.unique is True
    assert [column.name for column in active.columns] == ["repository_id"]
    assert str(active.dialect_options["postgresql"]["where"]) == (
        "status IN ('queued', 'running')"
    )
