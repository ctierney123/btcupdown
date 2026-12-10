"""Collect Polymarket markets and trades for one or more horizons."""

from datetime import datetime, timezone

from btcupdown.config import POLYMARKET_SERIES, ProjectPaths
from btcupdown.http.json_client import RetryingJsonClient
from btcupdown.parse.time_units import UtcDateWindow
from btcupdown.pipeline.result import CollectResult
from btcupdown.sources.polymarket.catalog import PolymarketCatalogCollector
from btcupdown.sources.polymarket.trades import PolymarketTradeCollector
from btcupdown.storage.progress_log import FailureLog


class PolymarketCollectJob:
    """Run the catalog walk and then the trade walk.

    Each horizon has its own output directory.
    A catalog failure for one horizon does not stop the other horizon.
    """

    def __init__(self, paths: ProjectPaths, log) -> None:
        client = RetryingJsonClient(min_interval_seconds=0.2)
        self._paths = paths
        self._log = log
        self._catalog = PolymarketCatalogCollector(client, paths, log)
        self._trades = PolymarketTradeCollector(client, paths, log)
        self._failures = FailureLog(paths.failures)

    def run(
        self,
        horizons: list[str],
        window: UtcDateWindow,
        include_makers: bool,
        max_markets: int,
    ) -> CollectResult:
        """Collect every requested horizon."""
        today = datetime.now(timezone.utc).date()
        result = CollectResult()
        for horizon in horizons:
            result.add(self._one_horizon(horizon, window, today, include_makers, max_markets))
        return result

    def _one_horizon(
        self,
        horizon: str,
        window: UtcDateWindow,
        today,
        include_makers: bool,
        max_markets: int,
    ) -> CollectResult:
        """Collect one horizon. A catalog error is one failure."""
        spec = POLYMARKET_SERIES[horizon]
        try:
            markets = self._catalog.collect(spec, window, today)
        except Exception as exc:
            self._failures.add(f"polymarket-{horizon}", str(exc))
            self._log.info(f"polymarket {horizon} catalog failed: {exc}")
            failed = CollectResult()
            failed.failed = 1
            return failed
        return self._trades.collect(markets, include_makers, max_markets)
