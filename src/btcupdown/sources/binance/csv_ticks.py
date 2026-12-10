"""Read a Binance aggregate-trade CSV into one-second bars."""

import csv
import io
import zipfile
from pathlib import Path

from btcupdown.parse.time_units import EpochUnit
from btcupdown.sources.binance.second_bars import OneSecondBarBuilder


class AggTradeZipScanner:
    """Scan a daily aggregate-trade zip into a bar builder.

    The CSV may start with a header row.
    A header row does not start with a digit, so the scanner skips it.
    A bad data row increments bad_rows and does not stop the scan.
    """

    def __init__(self, builder: OneSecondBarBuilder | None = None) -> None:
        self.builder = builder or OneSecondBarBuilder()
        self.bad_rows = 0
        self._units = EpochUnit()

    def scan(self, zip_path: Path) -> OneSecondBarBuilder:
        """Read every file in the zip and return the builder."""
        with zipfile.ZipFile(zip_path) as archive:
            for name in archive.namelist():
                if name.endswith("/"):
                    continue
                with archive.open(name) as raw:
                    self._scan_stream(raw)
        return self.builder

    def _scan_stream(self, raw) -> None:
        """Read one CSV member."""
        text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
        try:
            for cells in csv.reader(text):
                self._consume(cells)
        finally:
            text.detach()

    def _consume(self, cells: list[str]) -> None:
        """Add one CSV row, or count it as bad."""
        if not cells or not cells[0][:1].isdigit():
            return
        try:
            self._add_cells(cells)
        except (ValueError, IndexError):
            self.bad_rows += 1

    def _add_cells(self, cells: list[str]) -> None:
        """Map the Binance column order onto one trade."""
        price = float(cells[1])
        quantity = float(cells[2])
        second = self._units.to_seconds(int(cells[5]))
        buyer_is_maker = cells[6].lower() == "true"
        self.builder.add(second, price, quantity, buyer_is_maker)
