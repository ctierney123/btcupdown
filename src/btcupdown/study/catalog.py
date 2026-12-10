"""Join clock cycles to the Polymarket market catalog.

The catalog is one small parquet file per horizon.
A live contract is a catalog row on or after the paper launch.
Rows before the launch stay in the file and are not live.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from btcupdown.study.clock import launch_unix


class MarketCalendar:
    """Set of Polymarket window starts for one horizon."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.starts = self._read(path)

    def masks(self, cycle_start: np.ndarray, horizon: str) -> tuple[np.ndarray, np.ndarray]:
        """Return catalog membership and the live-contract mask.

        catalog is true when the window start is in the market file.
        live is true when that row is also on or after the launch.
        """
        catalog = np.isin(cycle_start, self.starts)
        live = catalog & (cycle_start >= launch_unix(horizon))
        return catalog, live

    def _read(self, path: Path) -> np.ndarray:
        """Load unique window starts. A missing file yields an empty set."""
        if not path.exists():
            return np.array([], dtype=np.int64)
        table = pq.read_table(path, columns=["event_start_unix"])
        values = table.column("event_start_unix").to_numpy().astype(np.int64)
        return np.unique(values)
