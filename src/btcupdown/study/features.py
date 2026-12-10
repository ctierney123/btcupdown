"""Cutoff features. Every column stops before the push bin.

The label uses the final 10 seconds.
These columns do not.
History columns use earlier cycles only.
Context columns do not use the current path.
Inside columns do not use later cycles.
"""

from __future__ import annotations

import numpy as np

from btcupdown.study.clock import completed_bin_count
from btcupdown.study.intensity import IntensityScores
from btcupdown.study.panel_store import PanelFrame

FEATURE_SETS = ("context", "inside", "both")


class HistoryColumns:
    """Lag and trailing rates aligned to the full panel.

    Row i uses cycles before i.
    Changing row i does not change row i.
    It can change a later row.
    The panel must be sorted by window start.
    """

    def __init__(self, scores: IntensityScores) -> None:
        finite = np.where(np.isfinite(scores.pi), scores.pi, np.nan)
        clipped = np.log1p(np.clip(finite, 0.0, 500.0))
        legacy = scores.legacy.astype(np.float64)
        self.lag_log_pi = shift_one(clipped)
        self.lag_push_return = shift_one(scores.push_return.astype(np.float64))
        self.lag_log_gross = shift_one(np.log1p(scores.gross_sum))
        self.trail_log_pi_12 = rolling_past_mean(clipped, 12)
        self.trail_rate_72 = rolling_past_mean(legacy, 72)
        self.trail_rate_288 = rolling_past_mean(legacy, 288)


class CutoffFeatures:
    """Build one numeric matrix for a cutoff and a feature set.

    n_done is the number of finished bins.
    The matrix reads flow[:, :n_done] and bin_close[:, :n_done].
    Later bins stay out of the matrix.
    """

    def build(
        self,
        frame: PanelFrame,
        history: HistoryColumns,
        row_index: np.ndarray,
        cutoff: int,
        kind: str,
    ) -> tuple[np.ndarray, list[str]]:
        """Return X and the column names for the selected rows."""
        if kind not in FEATURE_SETS:
            raise ValueError(kind)
        parts: list[np.ndarray] = []
        names: list[str] = []
        if kind in ("context", "both"):
            block, block_names = self._context(frame, history, row_index)
            parts.append(block)
            names.extend(block_names)
        if kind in ("inside", "both"):
            block, block_names = self._inside(frame, row_index, cutoff)
            parts.append(block)
            names.extend(block_names)
        return np.hstack(parts), names

    def _context(
        self, frame: PanelFrame, history: HistoryColumns, row_index: np.ndarray
    ) -> tuple[np.ndarray, list[str]]:
        """Build calendar and past-cycle columns.

        The hour and the weekday are known before the window opens.
        Lag columns are the previous cycle.
        Trailing rates end at the previous cycle.
        """
        hour = frame.hour[row_index].astype(np.float64)
        dow = ((frame.start[row_index] // 86400) + 3) % 7
        dow = dow.astype(np.float64)
        columns = [
            np.sin(2 * np.pi * hour / 24.0),
            np.cos(2 * np.pi * hour / 24.0),
            np.sin(2 * np.pi * dow / 7.0),
            np.cos(2 * np.pi * dow / 7.0),
            history.lag_log_pi[row_index],
            history.lag_push_return[row_index],
            history.lag_log_gross[row_index],
            history.trail_log_pi_12[row_index],
            history.trail_rate_72[row_index],
            history.trail_rate_288[row_index],
        ]
        names = [
            "hour_sin",
            "hour_cos",
            "dow_sin",
            "dow_cos",
            "lag_log_pi",
            "lag_push_return",
            "lag_log_gross",
            "trail_log_pi_12",
            "trail_rate_72",
            "trail_rate_288",
        ]
        return np.column_stack(columns), names

    def _inside(
        self, frame: PanelFrame, row_index: np.ndarray, cutoff: int
    ) -> tuple[np.ndarray, list[str]]:
        """Build path columns from finished bins only.

        The last six signed logs describe the recent path.
        early_ratio compares the latest finished bin with earlier finished bins.
        At the 10-second cutoff the latest finished bin is still before the push.
        """
        n_done = completed_bin_count(frame.horizon, cutoff)
        if n_done < 6:
            raise ValueError(f"cutoff {cutoff} leaves only {n_done} bins")
        flow = frame.flow[row_index, :n_done]
        closes = frame.bin_close[row_index, :n_done]
        trades = frame.trades[row_index, :n_done]
        signed = np.sign(flow) * np.log1p(np.abs(flow))
        absolute = np.abs(flow)
        last = absolute[:, -1]
        prior_median = np.median(absolute[:, :-1], axis=1)
        early_ratio = last / np.maximum(prior_median, 1.0)
        share = absolute[:, -3:].sum(axis=1) / np.maximum(absolute.sum(axis=1), 1.0)
        ramp = (last - absolute[:, -6]) / (absolute[:, -6] + 1.0)
        ret_so_far = _return(closes[:, -1], frame.open_px[row_index])
        ret_30s = _return(closes[:, -1], closes[:, -4])
        step = closes[:, 1:] / np.maximum(closes[:, :-1], 1.0) - 1.0
        vol = step.std(axis=1)
        log_cum = np.log1p(absolute.sum(axis=1))
        max_over = absolute.max(axis=1) / np.maximum(np.median(absolute, axis=1), 1.0)
        mean_trades = np.maximum(trades.mean(axis=1), 1.0)
        burst = trades[:, -1] / mean_trades
        log_trades = np.log1p(trades[:, -1])
        block = np.column_stack(
            [
                signed[:, -6:],
                early_ratio,
                share,
                ramp,
                ret_so_far,
                ret_30s,
                vol,
                log_cum,
                max_over,
                burst,
                log_trades,
            ]
        )
        names = [f"signed_log_lag{6 - i}" for i in range(6)]
        names.extend(
            [
                "early_ratio",
                "share_last3",
                "ramp",
                "ret_so_far",
                "ret_30s",
                "vol",
                "log_cum_abs",
                "max_over_median",
                "trade_burst",
                "log_trades_last",
            ]
        )
        return block, names


def shift_one(values: np.ndarray) -> np.ndarray:
    """Move each value to the next row. The first row becomes missing."""
    out = np.full(len(values), np.nan, dtype=np.float64)
    if len(values) > 1:
        out[1:] = values[:-1]
    return out


def rolling_past_mean(values: np.ndarray, window: int) -> np.ndarray:
    """Mean of the previous window rows. The current row is excluded.

    Missing values do not enter the sum.
    They also do not enter the count.
    A row with no past finite values stays missing.
    """
    finite = np.isfinite(values)
    clean = np.where(finite, values, 0.0)
    weight = finite.astype(np.float64)
    c_val = np.cumsum(clean)
    c_w = np.cumsum(weight)
    out = np.full(len(values), np.nan, dtype=np.float64)
    if len(values) < 2:
        return out
    index = np.arange(1, len(values))
    end = index - 1
    start = index - window - 1
    sum_v = c_val[end].copy()
    sum_w = c_w[end].copy()
    has_start = start >= 0
    sum_v[has_start] -= c_val[start[has_start]]
    sum_w[has_start] -= c_w[start[has_start]]
    good = sum_w > 0
    means = np.full(index.shape, np.nan)
    means[good] = sum_v[good] / sum_w[good]
    out[1:] = means
    return out


def _return(later: np.ndarray, earlier: np.ndarray) -> np.ndarray:
    """Return a simple price change. Tiny prices stay at zero."""
    out = np.zeros(later.shape[0], dtype=np.float64)
    ok = np.abs(earlier) > 1.0
    out[ok] = later[ok] / earlier[ok] - 1.0
    return out
