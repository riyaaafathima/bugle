import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID, uuid4

from bugle.modules.analysis.domain.exceptions import (
    InvalidAnalysisJobError,
    InvalidAnalysisJobTransitionError,
)

ERROR_CODE_MAX_LENGTH = 64
ERROR_MESSAGE_MAX_LENGTH = 1000
COMMIT_SHA_MAX_LENGTH = 64

_ERROR_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_COMMIT_SHA_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


class AnalysisJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    @property
    def is_active(self) -> bool:
        return self in ACTIVE_STATUSES

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_STATUSES


ACTIVE_STATUSES = frozenset({AnalysisJobStatus.QUEUED, AnalysisJobStatus.RUNNING})
TERMINAL_STATUSES = frozenset({AnalysisJobStatus.SUCCEEDED, AnalysisJobStatus.FAILED})


class AnalysisStage(StrEnum):
    """Processing stages, in execution order."""

    CLONING = "cloning"
    DISCOVERING_FILES = "discovering_files"
    PARSING = "parsing"
    BUILDING_GRAPH = "building_graph"
    INVESTIGATING = "investigating"


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, kw_only=True, slots=True)
class AnalysisJob:
    """One attempt to process a repository.

    Instances are immutable and validated on construction; state changes go
    through the transition methods, which return a new validated instance.
    """

    repository_id: UUID
    id: UUID = field(default_factory=uuid4)
    status: AnalysisJobStatus = AnalysisJobStatus.QUEUED
    stage: AnalysisStage | None = None
    attempt: int = 0
    commit_sha: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime = field(default_factory=_utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    heartbeat_at: datetime | None = None
    last_dispatched_at: datetime | None = None

    def __post_init__(self) -> None:
        _set(self, "status", _coerce(AnalysisJobStatus, self.status, "status"))
        if self.stage is not None:
            _set(self, "stage", _coerce(AnalysisStage, self.stage, "stage"))
        for name in (
            "created_at",
            "started_at",
            "finished_at",
            "heartbeat_at",
            "last_dispatched_at",
        ):
            value = getattr(self, name)
            if value is not None or name == "created_at":
                _set(self, name, _as_utc(value, name))
        self._validate()

    @property
    def is_active(self) -> bool:
        return self.status.is_active

    @property
    def is_terminal(self) -> bool:
        return self.status.is_terminal

    def start(self, *, now: datetime | None = None) -> Self:
        """Claim a queued job: ``queued`` -> ``running`` at the first stage."""
        self._require(AnalysisJobStatus.QUEUED, "start")
        moment = now or _utc_now()
        return replace(
            self,
            status=AnalysisJobStatus.RUNNING,
            stage=AnalysisStage.CLONING,
            attempt=self.attempt + 1,
            started_at=moment,
            heartbeat_at=moment,
        )

    def enter_stage(self, stage: AnalysisStage, *, now: datetime | None = None) -> Self:
        self._require(AnalysisJobStatus.RUNNING, "change stage of")
        return replace(self, stage=stage, heartbeat_at=now or _utc_now())

    def record_heartbeat(self, *, now: datetime | None = None) -> Self:
        self._require(AnalysisJobStatus.RUNNING, "record a heartbeat for")
        return replace(self, heartbeat_at=now or _utc_now())

    def record_commit(self, commit_sha: str) -> Self:
        self._require(AnalysisJobStatus.RUNNING, "record a commit for")
        return replace(self, commit_sha=commit_sha)

    def succeed(self, *, now: datetime | None = None) -> Self:
        self._require(AnalysisJobStatus.RUNNING, "complete")
        return replace(
            self, status=AnalysisJobStatus.SUCCEEDED, finished_at=now or _utc_now()
        )

    def fail(
        self, *, error_code: str, error_message: str, now: datetime | None = None
    ) -> Self:
        """Fail an active job. The current stage is kept to show where it failed."""
        if not self.is_active:
            raise InvalidAnalysisJobTransitionError(self.status, "fail")
        return replace(
            self,
            status=AnalysisJobStatus.FAILED,
            error_code=error_code,
            error_message=error_message,
            finished_at=now or _utc_now(),
        )

    def _require(self, status: AnalysisJobStatus, action: str) -> None:
        if self.status is not status:
            raise InvalidAnalysisJobTransitionError(self.status, action)

    def _validate(self) -> None:
        if type(self.attempt) is not int or self.attempt < 0:
            raise InvalidAnalysisJobError("attempt must be a non-negative integer.")

        if self.is_terminal and self.finished_at is None:
            raise InvalidAnalysisJobError(f"A {self.status} job requires finished_at.")
        if not self.is_terminal and self.finished_at is not None:
            raise InvalidAnalysisJobError(
                f"A {self.status} job must not have finished_at."
            )
        if self.status is AnalysisJobStatus.RUNNING and (
            self.started_at is None or self.stage is None
        ):
            raise InvalidAnalysisJobError(
                "A running job requires started_at and stage."
            )

        if self.status is AnalysisJobStatus.FAILED:
            if self.error_code is None or self.error_message is None:
                raise InvalidAnalysisJobError(
                    "A failed job requires error_code and error_message."
                )
        elif self.error_code is not None or self.error_message is not None:
            raise InvalidAnalysisJobError("Only failed jobs may carry error details.")

        if self.error_code is not None and (
            len(self.error_code) > ERROR_CODE_MAX_LENGTH
            or not _ERROR_CODE_PATTERN.match(self.error_code)
        ):
            raise InvalidAnalysisJobError(
                "error_code must be a short snake_case identifier."
            )
        if self.error_message is not None and not (
            0 < len(self.error_message) <= ERROR_MESSAGE_MAX_LENGTH
        ):
            raise InvalidAnalysisJobError(
                f"error_message must be 1 to {ERROR_MESSAGE_MAX_LENGTH} characters."
            )
        if self.commit_sha is not None and not _COMMIT_SHA_PATTERN.match(
            self.commit_sha
        ):
            raise InvalidAnalysisJobError(
                "commit_sha must be a lowercase hexadecimal Git object ID."
            )

        if self.started_at is not None and self.started_at < self.created_at:
            raise InvalidAnalysisJobError("started_at must not precede created_at.")
        if (
            self.last_dispatched_at is not None
            and self.last_dispatched_at < self.created_at
        ):
            raise InvalidAnalysisJobError(
                "last_dispatched_at must not precede created_at."
            )
        if self.finished_at is not None and self.finished_at < (
            self.started_at or self.created_at
        ):
            raise InvalidAnalysisJobError("finished_at must not precede the job start.")


def _set(job: AnalysisJob, name: str, value: object) -> None:
    object.__setattr__(job, name, value)


def _coerce[E: StrEnum](enum: type[E], value: object, name: str) -> E:
    try:
        return enum(value)
    except ValueError as exc:
        raise InvalidAnalysisJobError(f"Invalid {name}: {value!r}.") from exc


def _as_utc(value: object, name: str) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise InvalidAnalysisJobError(f"{name} must be a timezone-aware datetime.")
    return value.astimezone(UTC)
