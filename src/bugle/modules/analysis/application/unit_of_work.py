from contextlib import AbstractContextManager
from typing import Protocol

from bugle.modules.analysis.application.analysis_job_outbox_store import (
    AnalysisJobOutboxStore,
)
from bugle.modules.analysis.application.analysis_job_store import AnalysisJobStore
from bugle.modules.code_intelligence.application.graph_store import GraphStore
from bugle.modules.repository.application import RepositoryStore


class AnalysisUnitOfWork(Protocol):
    """Stores sharing one database transaction."""

    @property
    def jobs(self) -> AnalysisJobStore: ...

    @property
    def repositories(self) -> RepositoryStore: ...

    @property
    def graphs(self) -> GraphStore: ...

    @property
    def outbox(self) -> AnalysisJobOutboxStore: ...


class AnalysisUnitOfWorkFactory(Protocol):
    """Open a short, independent transaction.

    Leaving the block commits; leaving it through an exception rolls back. Each
    call uses its own session, never a request-scoped one.
    """

    def __call__(self) -> AbstractContextManager[AnalysisUnitOfWork]: ...
