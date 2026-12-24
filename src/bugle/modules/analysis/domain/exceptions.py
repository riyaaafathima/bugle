class AnalysisJobError(Exception):
    """Base error for analysis job domain rules."""


class InvalidAnalysisJobError(AnalysisJobError, ValueError):
    """Raised when an analysis job would be in an invalid state."""


class InvalidAnalysisJobTransitionError(AnalysisJobError):
    """Raised when a state change is not allowed from the job's current status."""

    def __init__(self, status: str, action: str) -> None:
        self.status = status
        self.action = action
        super().__init__(f"Cannot {action} an analysis job that is {status}.")
