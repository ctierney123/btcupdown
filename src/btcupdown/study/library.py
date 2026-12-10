"""Load compact panels and the market-catalog flags.

The 1-second bars are not read here.
The caller builds those panels first.
"""

from __future__ import annotations

from btcupdown.config import ProjectPaths
from btcupdown.study.catalog import MarketCalendar
from btcupdown.study.features import HistoryColumns
from btcupdown.study.intensity import IntensityScores
from btcupdown.study.panel_store import PanelFrame


class StudyLibrary:
    """Hold one horizon of arrays for the descriptive tables and the models."""

    def __init__(self, paths: ProjectPaths) -> None:
        self.paths = paths
        self.frames: dict[str, PanelFrame] = {}
        self.scores: dict[str, IntensityScores] = {}
        self.history: dict[str, HistoryColumns] = {}
        self.catalog: dict = {}
        self.live: dict = {}

    def load(self) -> None:
        """Read both horizon panels and join the catalog starts."""
        for horizon in ("5m", "15m"):
            path = self.paths.study_dir / f"cycles_{horizon}.parquet"
            frame = PanelFrame(path, horizon)
            scores = IntensityScores(frame)
            markets = self.paths.polymarket_markets / f"horizon={horizon}" / "markets.parquet"
            catalog, live = MarketCalendar(markets).masks(frame.start, horizon)
            self.frames[horizon] = frame
            self.scores[horizon] = scores
            self.history[horizon] = HistoryColumns(scores)
            self.catalog[horizon] = catalog
            self.live[horizon] = live
            print(
                f"loaded {horizon} cycles={frame.start.size} live={int(live.sum())}",
                flush=True,
            )
