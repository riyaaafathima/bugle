from datetime import UTC

from bugle.modules.repository.domain import Repository
from bugle.modules.repository.infrastructure.models import RepositoryModel


def to_model(repository: Repository) -> RepositoryModel:
    return RepositoryModel(
        id=repository.id,
        name=repository.name,
        remote_url=repository.remote_url,
        default_branch=repository.default_branch,
        status=repository.status,
        created_at=repository.created_at,
    )


def to_entity(model: RepositoryModel) -> Repository:
    return Repository(
        id=model.id,
        name=model.name,
        remote_url=model.remote_url,
        default_branch=model.default_branch,
        status=model.status,
        # PostgreSQL returns timestamptz in the session time zone; the domain uses UTC.
        created_at=model.created_at.astimezone(UTC),
    )
