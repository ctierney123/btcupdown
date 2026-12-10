"""Stream a large file to disk."""

from pathlib import Path

import requests

from btcupdown.config import USER_AGENT
from btcupdown.http.errors import MissingResource


class FileDownloader:
    """Download one URL to a path.

    The bytes land in a partial file first.
    The partial file replaces the destination after the body is complete.
    A 404 raises MissingResource and leaves no partial file.
    """

    def __init__(self, timeout_seconds: float = 120) -> None:
        self._timeout = timeout_seconds
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})

    def download(self, url: str, destination: Path) -> Path:
        """Save url to destination and return that path."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(destination.name + ".part")
        try:
            self._write_partial(url, partial)
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        partial.replace(destination)
        return destination

    def _write_partial(self, url: str, partial: Path) -> None:
        """Stream the body into the partial path."""
        with self._session.get(url, stream=True, timeout=self._timeout) as response:
            if response.status_code == 404:
                raise MissingResource(url)
            response.raise_for_status()
            written = 0
            next_report = 10 * 1024 * 1024
            with partial.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    handle.write(chunk)
                    written += len(chunk)
                    if written >= next_report:
                        print(
                            f"downloaded {written // (1024 * 1024)} MB {partial.name}",
                            flush=True,
                        )
                        next_report += 10 * 1024 * 1024
