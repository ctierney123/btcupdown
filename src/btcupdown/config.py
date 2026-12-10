"""Paths, hosts, and the paper sample windows."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path


USER_AGENT = "btcupdown-cs541/0.1 (academic research; public market data)"

GAMMA_BASE = "https://gamma-api.polymarket.com"
POLYMARKET_DATA_BASE = "https://data-api.polymarket.com"
KALSHI_BASE = "https://api.elections.kalshi.com/trade-api/v2"
BINANCE_VISION = "https://data.binance.vision"
# data-stream.binance.vision serves public market data.
# stream.binance.com returned HTTP 451 on 2026-12-06 from this network.
BINANCE_WS = (
    "wss://data-stream.binance.vision/stream"
    "?streams=btcusdt@aggTrade/btcusdt@bookTicker"
)

BINANCE_SYMBOL = "BTCUSDT"
KALSHI_SERIES = "KXBTC15M"

# Inclusive UTC dates from Dai, Jia, and Yu (2026).
# post-average ends on the last full Binance day known on 2026-12-06.
PAPER_PRESETS: dict[str, tuple[date, date]] = {
    "p1": (date(2025, 7, 1), date(2025, 10, 8)),
    "p2": (date(2025, 10, 9), date(2026, 2, 11)),
    "p3": (date(2026, 2, 12), date(2026, 4, 8)),
    "pre-average": (date(2026, 2, 12), date(2026, 8, 6)),
    "post-average": (date(2026, 8, 14), date(2026, 12, 5)),
}


@dataclass(frozen=True)
class PolymarketSeriesSpec:
    """One recurring BTC up/down series on Polymarket.

    horizon is the short name used in output paths.
    series_slug is the Gamma filter.
    window_seconds is the contract length.
    observed_origin is the first day the keyset returned on 2026-12-06.
    The origin picks a short walk direction. It does not drop rows.
    """

    horizon: str
    series_slug: str
    window_seconds: int
    observed_origin: date


POLYMARKET_SERIES: dict[str, PolymarketSeriesSpec] = {
    "5m": PolymarketSeriesSpec(
        "5m", "btc-up-or-down-5m", 300, date(2025, 12, 18)
    ),
    "15m": PolymarketSeriesSpec(
        "15m", "btc-up-or-down-15m", 900, date(2025, 9, 13)
    ),
}


class ProjectPaths:
    """Build the data directories for one project root.

    The root is the repository directory.
    Raw downloads and processed parquet files live under data/.
    data/ is gitignored.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.data_root = root / "data"
        self.raw_binance = self.data_root / "raw" / "binance" / "aggTrades"
        self.binance_bars = self.data_root / "processed" / "binance" / "btcusdt_1s"
        self.binance_live = self.data_root / "processed" / "binance" / "live"
        self.polymarket_markets = (
            self.data_root / "processed" / "polymarket" / "markets"
        )
        self.polymarket_trades = (
            self.data_root / "processed" / "polymarket" / "trades"
        )
        self.kalshi_markets = self.data_root / "processed" / "kalshi" / "markets"
        self.kalshi_candles = self.data_root / "processed" / "kalshi" / "candles"
        self.failures = self.data_root / "processed" / "failures.jsonl"
        # Compact cycle panels. The 1-second bars stay on disk.
        self.study_dir = self.data_root / "processed" / "study"
        self.reports_dir = root / "reports"
