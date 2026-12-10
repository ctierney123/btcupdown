"""Build cycle panels from one Binance day at a time.

The builder holds one day of seconds, then drops it.
The crash day is read only to carry the last price forward.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np

from btcupdown.config import ProjectPaths
from btcupdown.study.clock import is_excluded_day
from btcupdown.study.day_fold import DayBarFolder
from btcupdown.study.panel_store import PanelStore


class PanelBuilder:
    """Fold every stored UTC day into 5-minute and 15-minute panels."""

    def __init__(self, paths: ProjectPaths) -> None:
        self.paths = paths
        self.folder = DayBarFolder()

    def probe_p3(self) -> dict:
        """Fold P3 only and check the paper's cycle count and push cut.

        This pass does not write a panel.
        Price carry from the day before P3 is not required for flow.
        A bad bin alignment shows up here, before the full history is folded.
        """
        flows = []
        grosses = []
        carry = None
        day = date(2026, 2, 12)
        end = date(2026, 4, 8)
        while day <= end:
            bars = self.paths.binance_bars / f"date={day.isoformat()}" / "bars.parquet"
            folded, carry = self.folder.fold_file(bars, day, carry)
            cycles = folded["5m"]
            flows.append(cycles.flow)
            grosses.append(cycles.gross.sum(axis=1))
            day += timedelta(days=1)
        flow = np.concatenate(flows, axis=0)
        gross = np.concatenate(grosses)
        body = np.abs(flow[:, :25])
        median = np.median(body, axis=1)
        numerator = np.abs(flow[:, -1])
        pi = np.full(numerator.shape, np.nan)
        keep = median > 0
        pi[keep] = numerator[keep] / median[keep]
        finite = pi[np.isfinite(pi)]
        result = {
            "cycles": int(flow.shape[0]),
            "p90": float(np.quantile(finite, 0.90)),
            "median_gross": float(np.median(gross)),
            "end_to_body": float(numerator.mean() / body.mean()),
        }
        print(
            "P3 probe "
            f"cycles={result['cycles']} p90={result['p90']:.4f} "
            f"median_gross={result['median_gross']:.0f} "
            f"end_to_body={result['end_to_body']:.3f}",
            flush=True,
        )
        if result["cycles"] != 16128:
            raise SystemExit("P3 probe cycle count is not 16128")
        if not 10.0 <= result["p90"] <= 25.0:
            raise SystemExit("P3 probe p90 is far from 16.11")
        return result

    def build(self) -> dict[str, int]:
        """Write both panels. Return the row count for each horizon.

        Existing panel files are removed first.
        A later day sees the previous day's last price.
        It does not see the previous day's raw trades.
        """
        day_dirs = self._day_dirs()
        stores = {
            horizon: PanelStore(self.paths.study_dir / f"cycles_{horizon}.parquet", horizon)
            for horizon in ("5m", "15m")
        }
        for store in stores.values():
            if store.path.exists():
                store.path.unlink()
        carry = None
        previous: date | None = None
        for index, day_dir in enumerate(day_dirs, start=1):
            day = date.fromisoformat(day_dir.name.split("=", 1)[1])
            self._warn_gap(previous, day)
            previous = day
            bars = day_dir / "bars.parquet"
            if not bars.exists():
                print(f"missing {bars}", flush=True)
                continue
            folded, carry = self.folder.fold_file(bars, day, carry)
            if is_excluded_day(day.year, day.month, day.day):
                print(f"skip {day.isoformat()} crash day", flush=True)
            for horizon, store in stores.items():
                cycles = folded.get(horizon)
                if cycles is not None:
                    store.append_day(cycles)
            if index == 1 or index % 25 == 0 or index == len(day_dirs):
                print(f"folded {day.isoformat()} ({index}/{len(day_dirs)})", flush=True)
        counts = {}
        for horizon, store in stores.items():
            store.close()
            counts[horizon] = store.rows
            print(f"panel {horizon} rows={store.rows}", flush=True)
        return counts

    def _day_dirs(self) -> list[Path]:
        """Return date directories in calendar order."""
        root = self.paths.binance_bars
        dirs = [path for path in root.glob("date=*") if path.is_dir()]
        return sorted(dirs, key=lambda path: path.name)

    def _warn_gap(self, previous: date | None, day: date) -> None:
        """Print a warning when a calendar day is missing."""
        if previous is None:
            return
        if day != previous + timedelta(days=1):
            print(f"gap after {previous.isoformat()} before {day.isoformat()}", flush=True)
