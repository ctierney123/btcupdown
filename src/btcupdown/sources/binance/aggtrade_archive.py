"""Download one Binance daily aggregate-trade zip and reduce it to bars."""

from datetime import date
from pathlib import Path

from btcupdown.config import BINANCE_SYMBOL, BINANCE_VISION
from btcupdown.http.file_downloader import FileDownloader
from btcupdown.sources.binance.checksum import Sha256FileCheck
from btcupdown.sources.binance.csv_ticks import AggTradeZipScanner


class AggTradeArchive:
    """Fetch and scan one UTC day of spot aggregate trades.

    The zip is reused when it is already on disk and the checksum matches.
    A checksum mismatch deletes the zip and downloads it once more.
    """

    def __init__(
        self,
        raw_dir: Path,
        downloader: FileDownloader | None = None,
        symbol: str = BINANCE_SYMBOL,
    ) -> None:
        self._raw_dir = raw_dir
        self._downloader = downloader or FileDownloader()
        self._symbol = symbol
        self._check = Sha256FileCheck()

    def ensure_zip(self, day: date) -> Path:
        """Return the local zip path for day."""
        zip_path = self._zip_path(day)
        if zip_path.exists() and self._checksum_ok(zip_path, day):
            return zip_path
        zip_path.unlink(missing_ok=True)
        self._downloader.download(self._zip_url(day), zip_path)
        if not self._checksum_ok(zip_path, day):
            zip_path.unlink(missing_ok=True)
            raise RuntimeError(f"checksum mismatch for {day.isoformat()}")
        return zip_path

    def rows_from_zip(self, zip_path: Path) -> tuple[list[dict], int]:
        """Return bar rows and the bad-row count."""
        scanner = AggTradeZipScanner()
        scanner.scan(zip_path)
        return scanner.builder.to_rows(), scanner.bad_rows

    def _checksum_ok(self, zip_path: Path, day: date) -> bool:
        """Download the sidecar and compare it with the zip."""
        sidecar = self._raw_dir / f"{self._file_stem(day)}.zip.CHECKSUM"
        if not sidecar.exists():
            self._downloader.download(self._zip_url(day) + ".CHECKSUM", sidecar)
        text = sidecar.read_text(encoding="utf-8")
        return self._check.matches(zip_path, text)

    def _zip_path(self, day: date) -> Path:
        return self._raw_dir / f"{self._file_stem(day)}.zip"

    def _file_stem(self, day: date) -> str:
        return f"{self._symbol}-aggTrades-{day.isoformat()}"

    def _zip_url(self, day: date) -> str:
        name = f"{self._file_stem(day)}.zip"
        return (
            f"{BINANCE_VISION}/data/spot/daily/aggTrades/{self._symbol}/{name}"
        )
