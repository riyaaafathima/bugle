from sqlalchemy import DateTime, Enum, String, Uuid

from bugle.infrastructure.database import Base
from bugle.modules.repository.domain import RepositoryStatus
from bugle.modules.repository.infrastructure import RepositoryModel

table = RepositoryModel.__table__


def test_maps_to_repositories_table() -> None:
    assert RepositoryModel.__tablename__ == "repositories"


def test_has_expected_columns() -> None:
    assert set(table.columns.keys()) == {
        "id",
        "name",
        "remote_url",
        "default_branch",
        "status",
        "created_at",
    }


def test_id_is_uuid_primary_key() -> None:
    assert [column.name for column in table.primary_key.columns] == ["id"]
    assert isinstance(table.c.id.type, Uuid)


def test_required_columns_are_not_nullable() -> None:
    for name in ("id", "name", "remote_url", "status", "created_at"):
        assert table.c[name].nullable is False, name


def test_default_branch_is_nullable() -> None:
    assert table.c.default_branch.nullable is True


def test_column_types() -> None:
    assert isinstance(table.c.name.type, String)
    assert isinstance(table.c.remote_url.type, String)
    assert isinstance(table.c.default_branch.type, String)
    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.type.timezone is True


def test_status_stores_domain_enum_values() -> None:
    status_type = table.c.status.type

    assert isinstance(status_type, Enum)
    assert status_type.enum_class is RepositoryStatus
    assert status_type.native_enum is False
    assert status_type.create_constraint is True
    assert status_type.enums == [status.value for status in RepositoryStatus]


def test_uses_shared_base_metadata() -> None:
    assert issubclass(RepositoryModel, Base)
    assert Base.metadata.tables["repositories"] is table
