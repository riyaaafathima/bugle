from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure.mappers import to_entity, to_model
from bugle.modules.repository.infrastructure.models import RepositoryModel


class SqlAlchemyRepositoryStore:
    """Persists Repository entities with a caller-owned SQLAlchemy Session.

    Methods flush so database errors surface immediately, but never commit:
    the caller decides when the unit of work is committed or rolled back.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, repository: Repository) -> None:
        self._session.merge(to_model(repository))
        self._session.flush()

    def get_by_id(self, repository_id: UUID) -> Repository | None:
        model = self._session.get(RepositoryModel, repository_id)
        return to_entity(model) if model is not None else None

    def get_by_remote_url(self, remote_url: str) -> Repository | None:
        statement = (
            select(RepositoryModel)
            .where(RepositoryModel.remote_url == remote_url)
            .order_by(RepositoryModel.created_at)
            .limit(1)
        )
        model = self._session.scalars(statement).first()
        return to_entity(model) if model is not None else None

    def list_all(self) -> list[Repository]:
        statement = select(RepositoryModel).order_by(
            RepositoryModel.created_at.desc(), RepositoryModel.id
        )
        return [to_entity(model) for model in self._session.scalars(statement)]

    def delete(self, repository_id: UUID) -> bool:
        model = self._session.get(RepositoryModel, repository_id)
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True
