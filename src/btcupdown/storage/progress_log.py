"""Resume logs for long collections."""

import json
from pathlib import Path


class CompletedKeyLog:
    """Remember which keys a collector already stored.

    The file is TSV. Each line is key, then mode.
    mode is taker or both.
    A later line for the same key replaces the earlier mode.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._modes: dict[str, str] = {}
        if path.exists():
            self._load()

    def covers(self, key: str, mode: str) -> bool:
        """Return True when the stored mode already satisfies mode.

        both covers a later taker request.
        taker does not cover a later both request.
        """
        have = self._modes.get(key)
        if have is None:
            return False
        if have == "both":
            return True
        return have == mode

    def mark(self, key: str, mode: str) -> None:
        """Append one completion line."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(f"{key}\t{mode}\n")
        self._modes[key] = mode

    def _load(self) -> None:
        """Read the TSV into memory."""
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            key, separator, mode = line.partition("\t")
            self._modes[key] = mode if separator else "taker"


class FailureLog:
    """Append a one-line JSON record for a failed key."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def add(self, key: str, message: str) -> None:
        """Store key and a short error string."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        record = {"key": key, "error": message[:300]}
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
