"""Fold one UTC day of 1-second bars into clock cycles.

The folder reads one parquet file.
It does not keep the file after the day is folded.
Missing seconds have zero flow.
Prices carry forward from the previous trade.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from btcupdown.study.clock import HORIZON_SECONDS, is_excluded_day


@dataclass
class DayCycles:
    """One horizon of cycles from a single UTC day.

    flow is signed taker dollar volume for each 10-second bin.
    gross is taker-buy quote plus taker-sell quote for that bin.
    bin_close is the last filled price in that bin.
    """

    start: np.ndarray
    flow: np.ndarray
    gross: np.ndarray
    trades: np.ndarray
    bin_close: np.ndarray
    open_px: np.ndarray
    end_px: np.ndarray
    twap_px: np.ndarray


class DayBarFolder:
    """Turn one day file into 5-minute and 15-minute cycles.

    The day grid has 86,400 seconds.
    Both horizons divide that grid, so no cycle crosses midnight.
    The crash day 2025-10-10 returns no cycles.
    The last filled price still carries into the next day.
    """

    def fold_file(
        self, path: Path, day: date, carry_close: float | None
    ) -> tuple[dict[str, DayCycles], float | None]:
        """Fold one bars.parquet file.

        carry_close is the last known price from the previous day.
        The return value is the cycles and the new carry price.
        """
        signed, gross, trades, close, carry = self._second_grid(path, day, carry_close)
        if is_excluded_day(day.year, day.month, day.day):
            return {}, carry
        day_start = self._day_start(day)
        folded = {
            horizon: self._fold_horizon(signed, gross, trades, close, day_start, seconds)
            for horizon, seconds in HORIZON_SECONDS.items()
        }
        return folded, carry

    def _second_grid(
        self, path: Path, day: date, carry_close: float | None
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float | None]:
        """Place trades on a dense UTC-second grid.

        A second with no trade keeps zero flow.
        The price grid uses the last trade in that second.
        Empty seconds then copy the previous price.
        """
        table = pq.read_table(
            path,
            columns=["second_unix", "close", "buy_quote_qty", "sell_quote_qty", "trade_count"],
        )
        second = table.column("second_unix").to_numpy()
        buy = table.column("buy_quote_qty").to_numpy().astype(np.float64)
        sell = table.column("sell_quote_qty").to_numpy().astype(np.float64)
        trade_count = table.column("trade_count").to_numpy().astype(np.float64)
        close_raw = table.column("close").to_numpy().astype(np.float64)
        day_start = self._day_start(day)
        offset = second - day_start
        keep = (offset >= 0) & (offset < 86400)
        offset = offset[keep]
        order = np.argsort(offset, kind="mergesort")
        offset = offset[order]
        signed = np.zeros(86400, dtype=np.float64)
        gross = np.zeros(86400, dtype=np.float64)
        trades = np.zeros(86400, dtype=np.float64)
        close = np.full(86400, np.nan, dtype=np.float64)
        np.add.at(signed, offset, (buy[keep] - sell[keep])[order])
        np.add.at(gross, offset, (buy[keep] + sell[keep])[order])
        np.add.at(trades, offset, trade_count[keep][order])
        # Later rows in the same second replace the close.
        close[offset] = close_raw[keep][order]
        filled, carry = self._forward_fill(close, carry_close)
        return signed, gross, trades, filled, carry

    def _forward_fill(
        self, close: np.ndarray, carry_close: float | None
    ) -> tuple[np.ndarray, float | None]:
        """Copy the last known price into seconds with no trade.

        The first second of the day uses the previous day's carry
        when that second has no trade.
        The new carry is the last filled price of this day.
        A leading gap with no carry becomes price zero.
        Return features later ignore prices at or below one dollar.
        """
        values = close.copy()
        if carry_close is not None and np.isnan(values[0]):
            values[0] = carry_close
        known = ~np.isnan(values)
        if not np.any(known):
            return np.zeros(values.shape, dtype=np.float64), carry_close
        positions = np.where(known, np.arange(values.size), 0)
        np.maximum.accumulate(positions, out=positions)
        filled = values[positions]
        if np.isnan(filled[0]):
            filled[: int(np.argmax(known))] = 0.0
        return filled, float(filled[-1])

    def _fold_horizon(
        self,
        signed: np.ndarray,
        gross: np.ndarray,
        trades: np.ndarray,
        close: np.ndarray,
        day_start: int,
        horizon_seconds: int,
    ) -> DayCycles:
        """Sum each window into 10-second bins.

        The price path is the filled 1-second close.
        TWAP here is the mean of those closes across the window.
        It is a Binance stand-in for the Chainlink average.
        """
        n_cycles = 86400 // horizon_seconds
        n_bins = horizon_seconds // 10
        flow = signed.reshape(n_cycles, n_bins, 10).sum(axis=2)
        gross_bin = gross.reshape(n_cycles, n_bins, 10).sum(axis=2)
        trade_bin = trades.reshape(n_cycles, n_bins, 10).sum(axis=2)
        prices = close.reshape(n_cycles, horizon_seconds)
        bin_close = prices[:, 9::10]
        start = day_start + np.arange(n_cycles, dtype=np.int64) * horizon_seconds
        return DayCycles(
            start=start,
            flow=flow,
            gross=gross_bin,
            trades=trade_bin,
            bin_close=bin_close,
            open_px=prices[:, 0].copy(),
            end_px=prices[:, -1].copy(),
            twap_px=prices.mean(axis=1),
        )

    def _day_start(self, day: date) -> int:
        """Return unix seconds at 00:00:00 UTC."""
        moment = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        return int(moment.timestamp())
