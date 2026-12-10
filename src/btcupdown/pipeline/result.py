"""Counts and console lines shared by the collect jobs."""


class CollectResult:
    """Count written files, skipped files, and failures."""

    def __init__(self) -> None:
        self.written = 0
        self.skipped = 0
        self.failed = 0

    def add(self, other: "CollectResult") -> None:
        """Add another result into this one."""
        self.written += other.written
        self.skipped += other.skipped
        self.failed += other.failed


class ConsoleLog:
    """Print one progress line."""

    def info(self, message: str) -> None:
        """Write message to stdout and flush it."""
        print(message, flush=True)
