from uuid import UUID


class AnalysisApplicationError(Exception):
    """Base error for analysis application logic."""


class ActiveAnalysisJobExistsError(AnalysisApplicationError):
    """Raised when a repository already has a queued or running analysis job."""

    def __init__(self, repository_id: UUID) -> None:
        self.repository_id = repository_id
        super().__init__(
            f"Repository {repository_id} already has an active analysis job."
        )


class AnalysisJobNotFoundError(AnalysisApplicationError):
    """Raised when no analysis job exists for the requested identifier."""

    def __init__(self, job_id: UUID) -> None:
        self.job_id = job_id
        super().__init__(f"Analysis job {job_id} was not found.")
