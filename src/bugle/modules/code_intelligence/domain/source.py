from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourcePosition:
    """Zero-based line and column; columns count bytes, not characters."""

    line: int
    column: int
