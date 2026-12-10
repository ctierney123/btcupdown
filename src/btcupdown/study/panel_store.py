"""Write and read compact cycle panels.

One row is one clock cycle.
The 1-second bars are not copied into the panel.
The writer flushes one day at a time.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from btcupdown.study.clock import bin_count, paper_slice, settlement_regime
from btcupdown.study.day_fold import DayCycles


class PanelStore:
    """Stream cycle rows into one parquet file per horizon.

    Rebuild deletes the old file first.
    A reader loads the compact panel, not the raw days.
    """

    def __init__(self, path: Path, horizon: str) -> None:
        self.path = path
        self.horizon = horizon
        self._writer: pq.ParquetWriter | None = None
        self.rows = 0

    def append_day(self, cycles: DayCycles) -> None:
        """Append one day of cycles for this horizon."""
        if cycles.start.size == 0:
            return
        table = self._table(cycles)
        if self._writer is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._writer = pq.ParquetWriter(self.path, table.schema, compression="zstd")
        self._writer.write_table(table)
        self.rows += cycles.start.size

    def close(self) -> None:
        """Close the parquet writer."""
        if self._writer is not None:
            self._writer.close()
            self._writer = None


    def _table(self, cycles: DayCycles) -> pa.Table:
        """Build one Arrow table for a day.

        Regime names are stored on the row.
        A later reader does not need to recompute them.
        """
        regime = [settlement_regime(self.horizon, int(s)) for s in cycles.start]
        slices = [paper_slice(self.horizon, int(s)) for s in cycles.start]
        hour = ((cycles.start // 3600) % 24).astype(np.int8)
        trades = np.rint(cycles.trades).astype(np.int32)
        return pa.table(
            {
                "cycle_start": pa.array(cycles.start.astype(np.int64)),
                "regime": pa.array(regime),
                "paper_slice": pa.array(slices),
                "hour": pa.array(hour),
                "signed_flow": _matrix_list(cycles.flow, pa.float64()),
                "gross_quote": _matrix_list(cycles.gross, pa.float64()),
                "trade_count": _matrix_list(trades, pa.int32()),
                "bin_close": _matrix_list(cycles.bin_close, pa.float64()),
                "open_px": pa.array(cycles.open_px.astype(np.float64)),
                "end_px": pa.array(cycles.end_px.astype(np.float64)),
                "twap_px": pa.array(cycles.twap_px.astype(np.float64)),
            }
        )


class PanelFrame:
    """In-memory cycle panel for one horizon.

    The arrays are the modeling input.
    They are much smaller than the 1-second store.
    """

    def __init__(self, path: Path, horizon: str) -> None:
        table = pq.read_table(path)
        self.horizon = horizon
        self.start = table.column("cycle_start").to_numpy()
        self.regime = np.array(table.column("regime").to_pylist())
        self.paper_slice = np.array(table.column("paper_slice").to_pylist())
        self.hour = table.column("hour").to_numpy().astype(np.int8)
        width = bin_count(horizon)
        self.flow = _list_matrix(table.column("signed_flow"), width).copy()
        self.gross = _list_matrix(table.column("gross_quote"), width).copy()
        self.trades = _list_matrix(table.column("trade_count"), width).copy()
        self.bin_close = _list_matrix(table.column("bin_close"), width).copy()
        self.open_px = table.column("open_px").to_numpy().astype(np.float64, copy=True)
        self.end_px = table.column("end_px").to_numpy().astype(np.float64, copy=True)
        self.twap_px = table.column("twap_px").to_numpy().astype(np.float64, copy=True)
        self._check_order()

    def _check_order(self) -> None:
        """Reject a panel that is not sorted by window start.

        Lags use the previous row.
        A shuffled file would turn those lags into future data.
        """
        if self.start.size and np.any(np.diff(self.start) <= 0):
            raise ValueError(f"{self.horizon} panel is not in time order")


def _matrix_list(matrix: np.ndarray, typ: pa.DataType) -> pa.ListArray:
    """Pack a dense matrix as a fixed-width list column."""
    n_rows, width = matrix.shape
    flat = pa.array(np.ascontiguousarray(matrix.reshape(-1)), type=typ)
    offsets = pa.array(np.arange(0, (n_rows + 1) * width, width, dtype=np.int32))
    return pa.ListArray.from_arrays(offsets, flat)


def _list_matrix(column: pa.ChunkedArray, width: int) -> np.ndarray:
    """Unpack a list column into a two-dimensional array."""
    flat = pc.list_flatten(column)
    values = np.asarray(flat.to_numpy(zero_copy_only=False))
    return values.reshape(-1, width)
