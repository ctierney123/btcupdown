"""Ex-post push scores. These arrays are labels, not features.

PushIntensity uses the final 10 seconds.
A cutoff model is not allowed to read that bin.
The functions here run only when the window is already over.
"""

from __future__ import annotations

import numpy as np

from btcupdown.study.clock import PAPER_PUSH_CUT, body_bin_count
from btcupdown.study.panel_store import PanelFrame


class IntensityScores:
    """Label columns aligned to one panel.

    pi is absolute push-bin flow divided by the body median.
    legacy marks the paper cut, 16.11.
    minute_pressure uses the last 60 seconds.
    window_pressure uses net flow over the whole window.
    """

    def __init__(self, frame: PanelFrame) -> None:
        self.pi = push_intensity(frame)
        self.legacy = self.pi >= PAPER_PUSH_CUT
        self.minute_pressure = minute_pressure(frame.flow)
        self.window_pressure = window_pressure(frame.flow)
        self.push_return = frame.bin_close[:, -1] - frame.bin_close[:, -2]
        self.minute_return = frame.bin_close[:, -1] - frame.bin_close[:, -7]
        self.settlement_return = self._settlement_return(frame)
        self.end_abs = np.abs(frame.flow[:, -1])
        self.body_abs_mean = np.abs(frame.flow[:, : body_bin_count(frame.horizon)]).mean(axis=1)
        self.gross_sum = frame.gross.sum(axis=1)
        self.end_share = self.end_abs / np.maximum(np.abs(frame.flow).sum(axis=1), 1.0)

    def _settlement_return(self, frame: PanelFrame) -> np.ndarray:
        """Return the Binance stand-in for the contract move.

        Point close uses the last 10 seconds.
        Minute close uses the last 60 seconds.
        An average close uses the window mean minus the open.
        """
        out = np.empty(frame.start.shape[0], dtype=np.float64)
        point = frame.regime == "point"
        minute = frame.regime == "minute"
        average = ~(point | minute)
        out[point] = self.push_return[point]
        out[minute] = self.minute_return[minute]
        out[average] = frame.twap_px[average] - frame.open_px[average]
        # Pre-contract rows have no settlement rule. Keep the push move.
        pre = frame.regime == "pre_contract"
        out[pre] = self.push_return[pre]
        return out


def push_intensity(frame: PanelFrame) -> np.ndarray:
    """Compute the paper PushIntensity for every cycle.

    The numerator is absolute signed flow in the last 10 seconds.
    The denominator is the median absolute flow of the body bins.
    A zero median with a nonzero push becomes infinity.
    A zero median and a zero push becomes zero.
    """
    body_n = body_bin_count(frame.horizon)
    body = np.abs(frame.flow[:, :body_n])
    median = np.median(body, axis=1)
    numerator = np.abs(frame.flow[:, -1])
    pi = np.full(frame.start.shape[0], np.nan, dtype=np.float64)
    positive = median > 0
    pi[positive] = numerator[positive] / median[positive]
    dead = ~positive
    pi[dead & (numerator > 0)] = np.inf
    pi[dead & (numerator == 0)] = 0.0
    return pi


def minute_pressure(flow: np.ndarray) -> np.ndarray:
    """Score net flow in the closing minute against the earlier bins.

    The numerator is absolute net signed flow in the last six bins.
    The denominator is the median absolute bin in the earlier bins.
    This is the flow that enters a minute-close settlement.
    It is not the paper's 10-second ratio.
    """
    closing = np.abs(flow[:, -6:].sum(axis=1))
    earlier = np.abs(flow[:, :-6])
    median = np.median(earlier, axis=1)
    score = np.zeros(flow.shape[0], dtype=np.float64)
    keep = median > 0
    score[keep] = closing[keep] / median[keep]
    return score


def future_pressure(flow: np.ndarray, n_done: int) -> np.ndarray:
    """Score absolute net flow after the cutoff, against the finished bins.

    The numerator starts at the first unfinished bin.
    The denominator is the median absolute finished bin.
    Finished flow is not in the numerator.
    The score is still an ex-post label. It is not a feature.
    """
    future = flow[:, n_done:]
    if future.size == 0:
        return np.zeros(flow.shape[0], dtype=np.float64)
    numer = np.abs(future.sum(axis=1))
    median = np.median(np.abs(flow[:, :n_done]), axis=1)
    score = np.zeros(flow.shape[0], dtype=np.float64)
    keep = median > 0
    score[keep] = numer[keep] / median[keep]
    return score


def window_pressure(flow: np.ndarray) -> np.ndarray:
    """Score net flow over the whole window against a typical bin.

    The numerator is absolute net signed flow across every bin.
    The denominator is the median absolute bin in the same window.
    Every bin enters a whole-window average, so the score uses all bins.
    The score is known only after the window ends.
    """
    net = np.abs(flow.sum(axis=1))
    median = np.median(np.abs(flow), axis=1)
    score = np.zeros(flow.shape[0], dtype=np.float64)
    keep = median > 0
    score[keep] = net[keep] / median[keep]
    return score
