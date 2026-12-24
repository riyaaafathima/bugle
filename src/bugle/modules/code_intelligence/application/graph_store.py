from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from bugle.modules.code_intelligence.application.stage_diagnostics import (
    StageDiagnostic,
)
from bugle.modules.code_intelligence.domain import CodeGraph

GRAPH_FORMAT_VERSION = 1
"""Format written by the current release."""

SUPPORTED_GRAPH_FORMAT_VERSIONS = frozenset({GRAPH_FORMAT_VERSION})
"""Versions this release can load. Unsupported stored versions are rejected."""


@dataclass(frozen=True, slots=True)
class GraphSnapshot:
    """A persisted code graph and the diagnostics collected while building it."""

    analysis_job_id: UUID
    graph: CodeGraph
    diagnostics: tuple[StageDiagnostic, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "diagnostics", tuple(self.diagnostics))


class GraphStore(Protocol):
    """Persistence port for immutable code-graph snapshots.

    Implementations flush but never commit; the caller owns the transaction.
    A failed save is undone on its own, leaving the caller's transaction usable.
    """

    def save(
        self,
        analysis_job_id: UUID,
        graph: CodeGraph,
        diagnostics: Sequence[StageDiagnostic],
    ) -> None:
        """Persist one snapshot for an analysis job.

        Writes ``GRAPH_FORMAT_VERSION``. The caller decides when a snapshot may
        be saved; a successful job is the intended owner. Raises
        ``GraphSnapshotExistsError`` if a snapshot already exists for the job.
        """
        ...

    def get_by_analysis_job_id(self, analysis_job_id: UUID) -> GraphSnapshot | None:
        """Return the snapshot for ``analysis_job_id``, or ``None`` if none exists.

        Raises ``UnsupportedGraphFormatError`` if the stored format version is
        not in ``SUPPORTED_GRAPH_FORMAT_VERSIONS``. Raises
        ``CorruptCodeGraphError`` if persisted rows cannot be reconstructed
        into a valid ``CodeGraph`` and diagnostic sequence. Reconstruction uses
        the existing ``CodeGraph`` constructor.
        """
        ...
