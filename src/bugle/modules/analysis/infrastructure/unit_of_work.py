from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from bugle.infrastructure.database import session_scope
from bugle.modules.analysis.infrastructure.analysis_job_outbox_store import (
    SqlAlchemyAnalysisJobOutboxStore,
)
from bugle.modules.analysis.infrastructure.analysis_job_store import (
    SqlAlchemyAnalysisJobStore,
)
from bugle.modules.code_intelligence.infrastructure.graph_store import (
    SqlAlchemyGraphStore,
)
from bugle.modules.repository.infrastructure import SqlAlchemyRepositoryStore


@dataclass(frozen=True, slots=True)
class SqlAlchemyAnalysisUnitOfWork:
    jobs: SqlAlchemyAnalysisJobStore
    repositories: SqlAlchemyRepositoryStore
    graphs: SqlAlchemyGraphStore
    outbox: SqlAlchemyAnalysisJobOutboxStore


class SqlAlchemyAnalysisUnitOfWorkFactory:
    """Opens a fresh session per unit of work; never a request-scoped one."""

    def __init__(self, session_factory: sessionmaker[Session] | None = None) -> None:
        self._session_factory = session_factory

    @contextmanager
    def __call__(self) -> Iterator[SqlAlchemyAnalysisUnitOfWork]:
        with session_scope(self._session_factory) as session:
            yield SqlAlchemyAnalysisUnitOfWork(
                jobs=SqlAlchemyAnalysisJobStore(session),
                repositories=SqlAlchemyRepositoryStore(session),
                graphs=SqlAlchemyGraphStore(session),
                outbox=SqlAlchemyAnalysisJobOutboxStore(session),
            )
