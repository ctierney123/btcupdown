"""Check a Binance SHA-256 sidecar file."""

import hashlib
from pathlib import Path


class Sha256FileCheck:
    """Compare a file with a Binance checksum sidecar.

    The sidecar text starts with the hex digest.
    A second token, when present, is the file name.
    The comparison uses the digest only.
    """

    def hash_text(self, checksum_file_text: str) -> str:
        """Return the expected digest from the sidecar text."""
        parts = checksum_file_text.strip().split()
        if not parts:
            raise ValueError("checksum file is empty")
        return parts[0].lower()

    def digest(self, path: Path) -> str:
        """Return the SHA-256 hex digest of path."""
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def matches(self, path: Path, checksum_file_text: str) -> bool:
        """Return True when path matches the sidecar digest."""
        return self.digest(path) == self.hash_text(checksum_file_text)
