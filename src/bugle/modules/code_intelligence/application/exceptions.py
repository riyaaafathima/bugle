class CodeIntelligenceError(Exception):
    """Base error for code intelligence logic."""


class FileDiscoveryError(CodeIntelligenceError):
    """Raised when the repository root itself cannot be inspected."""

    def __init__(self) -> None:
        super().__init__("The repository workspace is not a readable directory.")
