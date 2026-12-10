"""Ex-post rates. These tables are not predictions.

PushIntensity is known only after the last 10 seconds.
The rates answer how often that footprint shows up.
They do not use a model.
"""

from __future__ import annotations

import numpy as np

from btcupdown.study.clock import PAPER_PUSH_CUT, bin_count
from btcupdown.study.intensity import IntensityScores
from btcupdown.study.metrics import ProportionInterval
from btcupdown.study.panel_store import PanelFrame

SLICE_ORDER = (
    "p1",
    "p2",
    "p3",
    "gap",
    "pre_twap",
    "twap30_week",
    "twap60_paper",
    "twap60_late",
    "minute_close",
)

CONTRASTS = (
    ("launch_5m", "p2", "p3"),
    ("same_rule_later", "p3", "pre_twap"),
    ("point_to_twap", "pre_twap", "twap60_paper"),
    ("twap_paper_to_late", "twap60_paper", "twap60_late"),
    ("twap_late_to_minute", "twap60_late", "minute_close"),
)


class DescriptiveReport:
    """Summarize one horizon of cycles."""

    def __init__(
        self,
        frame: PanelFrame,
        scores: IntensityScores,
        catalog: np.ndarray,
        live: np.ndarray,
    ) -> None:
        self.frame = frame
        self.scores = scores
        self.catalog = catalog
        self.live = live
        self.intervals = ProportionInterval()

    def build(self) -> dict:
        """Return slice rows, contrasts, hours, and daily rates."""
        return {
            "horizon": self.frame.horizon,
            "cycles": int(self.frame.start.size),
            "catalog_cycles": int(self.catalog.sum()),
            "live_cycles": int(self.live.sum()),
            "slices": [self._slice(name) for name in SLICE_ORDER],
            "regimes": [self._group("regime", name) for name in self._names(self.frame.regime)],
            "contrasts": self._contrasts(),
            "boundary": self._boundary_rows(),
            "hourly": self._hourly(),
            "daily": self._daily(),
        }

    def replication(self) -> dict:
        """Compare the 5-minute P3 panel with the paper's published checks.

        The cycle count for a full P3 is 56 days times 288 cycles.
        The push cut stays 16.11 even if this p90 differs by a rounding step.
        """
        if self.frame.horizon != "5m":
            return {}
        p3 = self.frame.paper_slice == "p3"
        p1 = self.frame.paper_slice == "p1"
        return {
            "p3_cycles": int(p3.sum()),
            "p3_pi_p90": self._finite_quantile(p3, 0.90),
            "p3_median_gross": self._median(self.scores.gross_sum[p3]),
            "p3_end_to_body": self._end_to_body(p3),
            "p1_cycles": int(p1.sum()),
            "p1_end_to_body": self._end_to_body(p1),
            "paper_push_cut": PAPER_PUSH_CUT,
            "p3_expected_cycles": 16128,
        }

    def _slice(self, name: str) -> dict:
        """Summarize one paper slice. An empty slice still returns a row."""
        return self._group("paper_slice", name)

    def _group(self, field: str, name: str) -> dict:
        """Summarize cycles that share one label."""
        mask = getattr(self.frame, field) == name
        return self._summarize(mask, field, name)

    def _summarize(self, mask: np.ndarray, field: str, name: str) -> dict:
        """Compute rates and degree stats for one boolean mask."""
        n = int(mask.sum())
        legacy = self.scores.legacy[mask]
        hits = int(legacy.sum()) if n else 0
        low, high = self.intervals.wilson(hits, n)
        live = self.live[mask]
        live_hits = int((legacy & live).sum()) if n else 0
        live_n = int(live.sum()) if n else 0
        live_low, live_high = self.intervals.wilson(live_hits, live_n)
        fair = 1.0 / bin_count(self.frame.horizon)
        return {
            "field": field,
            "name": name,
            "cycles": n,
            "pushes": hits,
            "push_rate": (hits / n) if n else None,
            "push_low": low,
            "push_high": high,
            "live_cycles": live_n,
            "live_pushes": live_hits,
            "live_push_rate": (live_hits / live_n) if live_n else None,
            "live_low": live_low,
            "live_high": live_high,
            "median_pi": self._finite_quantile(mask, 0.50),
            "p90_pi": self._finite_quantile(mask, 0.90),
            "p99_pi": self._finite_quantile(mask, 0.99),
            "end_to_body": self._end_to_body(mask),
            "mean_end_share": self._mean(self.scores.end_share[mask]),
            "fair_end_share": fair,
            "flow_agree": self._agree(mask),
            "median_gross": self._median(self.scores.gross_sum[mask]),
            "median_minute_pressure": self._median(self.scores.minute_pressure[mask]),
            "median_window_pressure": self._median(self.scores.window_pressure[mask]),
            "p90_minute_pressure": self._quantile(self.scores.minute_pressure[mask], 0.90),
            "p90_window_pressure": self._quantile(self.scores.window_pressure[mask], 0.90),
        }

    def _contrasts(self) -> list[dict]:
        """Bootstrap the change in the legacy push rate between slices."""
        rows = []
        for name, left_name, right_name in CONTRASTS:
            left = self.scores.legacy[self.frame.paper_slice == left_name]
            right = self.scores.legacy[self.frame.paper_slice == right_name]
            if left.size == 0 or right.size == 0:
                continue
            diff = self.intervals.rate_difference(left, right)
            diff["name"] = name
            diff["left"] = left_name
            diff["right"] = right_name
            rows.append(diff)
        return rows

    def _boundary_rows(self) -> list[dict]:
        """Compare 5-minute cycles that land on a 15-minute expiry.

        Both groups use the 5-minute PushIntensity.
        The numerator is the same kind of last-10-second bin.
        A 15-minute expiry is also a 5-minute expiry.
        """
        if self.frame.horizon != "5m":
            return []
        boundary = (self.frame.start % 900) == 0
        rows = []
        for name in ("p3", "pre_twap", "twap60_paper", "twap60_late"):
            mask = self.frame.paper_slice == name
            if mask.sum() == 0:
                continue
            left = self.scores.legacy[mask & ~boundary]
            right = self.scores.legacy[mask & boundary]
            diff = self.intervals.rate_difference(left, right)
            diff["slice"] = name
            diff["left"] = "other_5m"
            diff["right"] = "also_15m_expiry"
            rows.append(diff)
        return rows

    def _hourly(self) -> list[dict]:
        """Push rate by UTC hour for the main slices."""
        rows = []
        keep = {"p2", "p3", "pre_twap", "twap60_paper", "twap60_late", "minute_close"}
        for name in SLICE_ORDER:
            if name not in keep:
                continue
            mask = self.frame.paper_slice == name
            if mask.sum() == 0:
                continue
            for hour in range(24):
                pick = mask & (self.frame.hour == hour)
                n = int(pick.sum())
                hits = int(self.scores.legacy[pick].sum()) if n else 0
                rows.append(
                    {
                        "slice": name,
                        "hour": hour,
                        "cycles": n,
                        "pushes": hits,
                        "push_rate": (hits / n) if n else None,
                    }
                )
        return rows

    def _daily(self) -> list[dict]:
        """One row per UTC date, plus a 7-observation rolling rate.

        The crash day is absent.
        The rolling window is seven stored dates, not seven civil dates.
        """
        days = self.frame.start.astype("datetime64[s]").astype("datetime64[D]")
        unique = np.unique(days)
        rows = []
        for day in unique:
            pick = days == day
            n = int(pick.sum())
            hits = int(self.scores.legacy[pick].sum())
            rows.append(
                {
                    "date": str(day),
                    "cycles": n,
                    "pushes": hits,
                    "push_rate": hits / n if n else None,
                }
            )
        rates = np.array([row["push_rate"] for row in rows], dtype=np.float64)
        rolling = np.full(rates.shape, np.nan)
        if rates.size >= 7:
            window = np.cumsum(rates)
            rolling[6:] = (window[6:] - np.concatenate([[0.0], window[:-7]])) / 7.0
        for row, value in zip(rows, rolling):
            row["roll7"] = None if not np.isfinite(value) else float(value)
        return rows

    def _agree(self, mask: np.ndarray) -> float | None:
        """Share of legacy pushes whose flow sign matches the push return."""
        if mask.sum() == 0:
            return None
        flow_sign = np.sign(self.frame.flow[mask, -1])
        ret_sign = np.sign(self.scores.push_return[mask])
        legacy = self.scores.legacy[mask]
        both = legacy & (flow_sign != 0) & (ret_sign != 0)
        if not both.any():
            return None
        return float((flow_sign[both] == ret_sign[both]).mean())

    def _end_to_body(self, mask: np.ndarray) -> float | None:
        """Mean push-bin absolute flow divided by the mean body bin."""
        if mask.sum() == 0:
            return None
        end = self.scores.end_abs[mask].mean()
        body = self.scores.body_abs_mean[mask].mean()
        if body <= 0:
            return None
        return float(end / body)

    def _finite_quantile(self, mask: np.ndarray, q: float) -> float | None:
        """Quantile of finite PushIntensity values."""
        if mask.sum() == 0:
            return None
        values = self.scores.pi[mask]
        values = values[np.isfinite(values)]
        if values.size == 0:
            return None
        return float(np.quantile(values, q))

    def _quantile(self, values: np.ndarray, q: float) -> float | None:
        """Quantile of a one-dimensional slice."""
        if values.size == 0:
            return None
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            return None
        return float(np.quantile(finite, q))

    def _median(self, values: np.ndarray) -> float | None:
        """Median of a one-dimensional slice."""
        return self._quantile(values, 0.50)

    def _mean(self, values: np.ndarray) -> float | None:
        """Mean of a one-dimensional slice."""
        if values.size == 0:
            return None
        return float(np.mean(values))

    def _names(self, values: np.ndarray) -> list[str]:
        """Stable unique names in first-seen order."""
        seen = []
        for value in values.tolist():
            if value not in seen:
                seen.append(value)
        return seen
