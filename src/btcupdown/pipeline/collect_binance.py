"""Collect Binance one-second bars for a UTC date range."""

from datetime import date, timedelta
from pathlib import Path

from btcupdown.config import ProjectPaths
from btcupdown.http.errors import MissingResource
from btcupdown.pipeline.result import CollectResult
from btcupdown.sources.binance.aggtrade_archive import AggTradeArchive
from btcupdown.storage.parquet_store import ParquetTableStore
from btcupdown.storage.progress_log import FailureLog
from btcupdown.storage.schemas import BINANCE_SECOND_BARS


class BinanceCollectJob:
    """Write one parquet file of one-second bars per UTC day.

    A day that already has bars.parquet is skipped.
    The daily zip is kept unless delete_zip is true.
    A 404 means Binance has not published that day yet.
    """

    def __init__(self, paths: ProjectPaths, log, delete_zip: bool = False) -> None:
        self._paths = paths
        self._log = log
        self._delete_zip = delete_zip
        self._archive = AggTradeArchive(paths.raw_binance)
        self._store = ParquetTableStore()
        self._failures = FailureLog(paths.failures)

    def run(self, start_day: date, end_day: date) -> CollectResult:
        """Collect each UTC day from start_day through end_day."""
        result = CollectResult()
        day = start_day
        while day <= end_day:
            self._one_day(day, result)
            day += timedelta(days=1)
        return result

    def _one_day(self, day: date, result: CollectResult) -> None:
        """Download and reduce one day, or record the failure."""
        output = self._paths.binance_bars / f"date={day.isoformat()}" / "bars.parquet"
        if output.exists():
            result.skipped += 1
            self._log.info(f"binance {day.isoformat()} already stored")
            return
        try:
            rows, bad_rows, zip_path = self._load_rows(day)
        except MissingResource:
            result.failed += 1
            self._log.info(
                f"binance {day.isoformat()} archive is not published yet. "
                "The daily file appears on the next UTC day."
            )
            return
        except Exception as exc:
            result.failed += 1
            self._failures.add(day.isoformat(), str(exc))
            self._log.info(f"binance {day.isoformat()} failed: {exc}")
            return
        self._store.write(output, rows, BINANCE_SECOND_BARS)
        if self._delete_zip:
            zip_path.unlink(missing_ok=True)
        result.written += 1
        self._log.info(
            f"binance {day.isoformat()} seconds={len(rows)} bad_rows={bad_rows}"
        )

    def _load_rows(self, day: date) -> tuple[list[dict], int, Path]:
        """Return bars, the bad-row count, and the zip path.

        An empty scan is an error.
        The caller deletes the zip only after the parquet write succeeds.
        """
        zip_path = self._archive.ensure_zip(day)
        rows, bad_rows = self._archive.rows_from_zip(zip_path)
        if not rows:
            raise RuntimeError(f"no trades parsed for {day.isoformat()}")
        return rows, bad_rows, zip_path
