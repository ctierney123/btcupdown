"""Tests for the cycle clock, the fold, and cutoff leakage."""

import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from btcupdown.study.clock import (
    LAUNCH_5M,
    MINUTE_FIRST,
    POINT_LAST,
    TWAP30_LAST_5M,
    TWAP60_LAST,
    completed_bin_count,
    settlement_regime,
)
from btcupdown.study.day_fold import DayBarFolder, DayCycles
from btcupdown.study.features import CutoffFeatures, HistoryColumns
from btcupdown.study.intensity import IntensityScores, future_pressure
from btcupdown.study.metrics import ProportionInterval
from btcupdown.study.models import ModelFactory
from btcupdown.study.panel_store import PanelFrame, PanelStore


class ClockTests(unittest.TestCase):
    """Settlement regime boundaries."""

    def test_five_minute_boundaries(self) -> None:
        """Each 5-minute boundary keeps the window that the notes name."""
        self.assertEqual(settlement_regime("5m", LAUNCH_5M - 300), "pre_contract")
        self.assertEqual(settlement_regime("5m", LAUNCH_5M), "point")
        self.assertEqual(settlement_regime("5m", POINT_LAST["5m"]), "point")
        self.assertEqual(settlement_regime("5m", POINT_LAST["5m"] + 300), "twap30")
        self.assertEqual(settlement_regime("5m", TWAP30_LAST_5M), "twap30")
        self.assertEqual(settlement_regime("5m", TWAP30_LAST_5M + 300), "twap60")
        self.assertEqual(settlement_regime("5m", TWAP60_LAST["5m"]), "twap60")
        self.assertEqual(settlement_regime("5m", MINUTE_FIRST["5m"]), "minute")

    def test_fifteen_minute_skips_the_30_second_week(self) -> None:
        """The 15-minute contract does not use the 30-second stream."""
        self.assertEqual(settlement_regime("15m", POINT_LAST["15m"] + 900), "twap60")
        self.assertEqual(settlement_regime("15m", TWAP60_LAST["15m"]), "twap60")
        self.assertEqual(settlement_regime("15m", MINUTE_FIRST["15m"]), "minute")

    def test_cutoff_bin_counts(self) -> None:
        """The push bin is unfinished at 10 seconds before expiry."""
        self.assertEqual(completed_bin_count("5m", 10), 29)
        self.assertEqual(completed_bin_count("5m", 30), 27)
        self.assertEqual(completed_bin_count("5m", 60), 24)
        self.assertEqual(completed_bin_count("5m", 120), 18)
        self.assertEqual(completed_bin_count("15m", 60), 84)


class FoldTests(unittest.TestCase):
    """Ten-second bin sums."""

    def test_last_bin_is_the_final_10_seconds(self) -> None:
        """Dollar flow in seconds 290-299 lands in bin 29."""
        signed = np.zeros(86400)
        for bin_index in range(25):
            signed[bin_index * 10] = 1.0
        signed[290:300] = 10.0
        close = np.full(86400, 100.0)
        gross = np.abs(signed)
        trades = np.ones(86400)
        cycles = DayBarFolder()._fold_horizon(signed, gross, trades, close, 0, 300)
        self.assertEqual(cycles.flow.shape, (288, 30))
        self.assertAlmostEqual(cycles.flow[0, 0], 1.0)
        self.assertAlmostEqual(cycles.flow[0, 29], 100.0)
        self.assertAlmostEqual(cycles.flow[0, 25], 0.0)

    def test_forward_fill_uses_the_carry(self) -> None:
        """An empty first second copies the previous day's price."""
        close = np.full(86400, np.nan)
        close[2] = 50.0
        filled, carry = DayBarFolder()._forward_fill(close, 40.0)
        self.assertAlmostEqual(filled[0], 40.0)
        self.assertAlmostEqual(filled[1], 40.0)
        self.assertAlmostEqual(filled[2], 50.0)
        self.assertAlmostEqual(filled[-1], 50.0)
        self.assertAlmostEqual(carry, 50.0)


class LeakageTests(unittest.TestCase):
    """Features stop before the push bin."""

    def test_future_bins_do_not_change_features(self) -> None:
        """A huge push bin leaves the 10-second features unchanged."""
        with TemporaryDirectory() as tmp:
            frame = _write_toy_panel(Path(tmp))
            frame.flow = np.array(frame.flow, copy=True)
            features = CutoffFeatures()
            rows = np.arange(frame.start.size)
            self.assertAlmostEqual(frame.flow[0, -1], 10.0)
            before, _ = features.build(frame, HistoryColumns(IntensityScores(frame)), rows, 10, "inside")
            frame.flow[:, -1] += 1.0e9
            after, _ = features.build(frame, HistoryColumns(IntensityScores(frame)), rows, 10, "inside")
            self.assertTrue(np.allclose(before, after))
            frame.flow[:, -2] += 25.0
            changed, _ = features.build(
                frame, HistoryColumns(IntensityScores(frame)), rows, 10, "inside"
            )
            self.assertFalse(np.allclose(before, changed))

    def test_cutoff_60_ignores_bins_after_23(self) -> None:
        """Bins 24 through 29 are still open 60 seconds before expiry."""
        with TemporaryDirectory() as tmp:
            frame = _write_toy_panel(Path(tmp))
            frame.flow = np.array(frame.flow, copy=True)
            features = CutoffFeatures()
            rows = np.arange(frame.start.size)
            history = HistoryColumns(IntensityScores(frame))
            before, _ = features.build(frame, history, rows, 60, "inside")
            frame.flow[:, 24:] += 1.0e9
            history = HistoryColumns(IntensityScores(frame))
            after, _ = features.build(frame, history, rows, 60, "inside")
            self.assertTrue(np.allclose(before, after))

    def test_future_pressure_excludes_finished_bins(self) -> None:
        """Unfinished flow changes the residual label. A finished bin does not."""
        flow = np.ones((1, 30))
        flow[0, -1] = 50.0
        base = future_pressure(flow, 29)
        self.assertAlmostEqual(base[0], 50.0)
        shifted = flow.copy()
        shifted[0, 0] = 1000.0
        self.assertAlmostEqual(future_pressure(shifted, 29)[0], base[0])
        pushed = flow.copy()
        pushed[0, -1] = 80.0
        self.assertAlmostEqual(future_pressure(pushed, 29)[0], 80.0)

    def test_lag_uses_the_previous_cycle_only(self) -> None:
        """The lag at row i equals the push score of row i-1."""
        with TemporaryDirectory() as tmp:
            frame = _write_toy_panel(Path(tmp))
            scores = IntensityScores(frame)
            history = HistoryColumns(scores)
            self.assertTrue(np.isnan(history.lag_log_pi[0]))
            self.assertAlmostEqual(history.lag_log_pi[1], np.log1p(scores.pi[0]))
            self.assertAlmostEqual(history.lag_log_pi[3], np.log1p(scores.pi[2]))
            self.assertNotAlmostEqual(history.lag_log_pi[3], np.log1p(scores.pi[3]))

    def test_unsorted_panel_is_rejected(self) -> None:
        """A shuffled panel would turn lags into future data."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.parquet"
            cycles = _toy_cycles()
            cycles.start = cycles.start[::-1].copy()
            store = PanelStore(path, "5m")
            store.append_day(cycles)
            store.close()
            with self.assertRaises(ValueError):
                PanelFrame(path, "5m")


class MetricTests(unittest.TestCase):
    """Small model and interval checks."""

    def test_wilson_stays_inside_the_unit_interval(self) -> None:
        """A zero count still has a positive upper bound."""
        low, high = ProportionInterval().wilson(0, 100)
        self.assertGreaterEqual(low, 0.0)
        self.assertLess(low, high)
        self.assertLessEqual(high, 1.0)

    def test_logit_fits_a_tiny_matrix(self) -> None:
        """The logistic pipeline accepts the current scikit-learn API."""
        rng = np.random.default_rng(7)
        x = rng.normal(size=(40, 5))
        y = (x[:, 0] > 0).astype(np.int8)
        for name in ("logit", "hgb", "rf"):
            model = ModelFactory().build(name)
            model.fit(x, y)
            score = model.score(x)
            self.assertEqual(score.shape, (40,))
            self.assertTrue(np.isfinite(score).all())


def _toy_cycles() -> DayCycles:
    """Four cycles with a known push-bin multiple."""
    n = 4
    flow = np.ones((n, 30))
    flow[:, -1] = np.array([10.0, 20.0, 30.0, 40.0])
    close = np.full((n, 30), 100.0)
    close[:, -1] = 101.0
    start = LAUNCH_5M + np.arange(n, dtype=np.int64) * 300
    return DayCycles(
        start=start,
        flow=flow,
        gross=np.ones((n, 30)),
        trades=np.ones((n, 30)),
        bin_close=close,
        open_px=np.full(n, 100.0),
        end_px=np.full(n, 101.0),
        twap_px=np.full(n, 100.2),
    )


def _write_toy_panel(root: Path) -> PanelFrame:
    """Write the toy cycles and load them back."""
    path = root / "cycles_5m.parquet"
    store = PanelStore(path, "5m")
    store.append_day(_toy_cycles())
    store.close()
    return PanelFrame(path, "5m")


if __name__ == "__main__":
    unittest.main()
