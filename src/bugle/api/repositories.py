from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from bugle.infrastructure.database import get_db
from bugle.modules.repository.application import (
    DuplicateRepositoryError,
    GetRepository,
    InvalidRepositoryRegistrationError,
    InvalidRepositoryUrlError,
    RegisterRepository,
    RepositoryNotFoundError,
    UnsupportedRepositoryUrlError,
)
from bugle.modules.repository.domain import Repository, RepositoryStatus
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore

router = APIRouter(tags=["repositories"])

REMOTE_URL_MAX_LENGTH = 2048
NAME_MAX_LENGTH = 255


class RegisterRepositoryRequest(BaseModel):
    """Matches the frontend URL field; name can be omitted and is derived from the URL."""

    remote_url: str = Field(
        ...,
        min_length=1,
        max_length=REMOTE_URL_MAX_LENGTH,
        description="Public GitHub HTTPS URL, e.g. https://github.com/owner/repo",
    )
    name: str | None = Field(
        default=None,
        max_length=NAME_MAX_LENGTH,
        description="Display name; defaults to the repository segment of the URL",
    )


class RepositoryResponse(BaseModel):
    id: UUID
    name: str
    remote_url: str
    default_branch: str | None
    status: RepositoryStatus
    created_at: datetime


def to_repository_response(repository: Repository) -> RepositoryResponse:
    return RepositoryResponse(
        id=repository.id,
        name=repository.name,
        remote_url=repository.remote_url,
        default_branch=repository.default_branch,
        status=repository.status,
        created_at=repository.created_at,
    )


@router.post(
    "/repositories",
    response_model=RepositoryResponse,
    status_code=201,
    responses={
        400: {"description": "Invalid or unsupported repository URL or name"},
        409: {"description": "Repository is already registered"},
    },
)
def register_repository(
    body: RegisterRepositoryRequest,
    db: Annotated[Session, Depends(get_db)],
) -> RepositoryResponse:
    store = SqlAlchemyRepositoryStore(db)
    use_case = RegisterRepository(store)
    try:
        repository = use_case.register(remote_url=body.remote_url, name=body.name)
        db.commit()
    except DuplicateRepositoryError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (
        InvalidRepositoryRegistrationError,
        InvalidRepositoryUrlError,
        UnsupportedRepositoryUrlError,
    ) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise
    return to_repository_response(repository)


@router.get(
    "/repositories/{repository_id}",
    response_model=RepositoryResponse,
    responses={404: {"description": "Repository not found"}},
)
def get_repository(
    repository_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> RepositoryResponse:
    use_case = GetRepository(SqlAlchemyRepositoryStore(db))
    try:
        repository = use_case.get(repository_id)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return to_repository_response(repository)
