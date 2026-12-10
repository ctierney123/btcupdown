"""Collect settled KXBTC15M markets and their one-minute candles."""

from datetime import datetime, timezone

from btcupdown.config import KALSHI_BASE, KALSHI_SERIES, ProjectPaths
from btcupdown.http.errors import MissingResource
from btcupdown.http.json_client import RetryingJsonClient
from btcupdown.parse.time_units import UtcDateWindow, parse_iso_utc
from btcupdown.pipeline.result import CollectResult
from btcupdown.sources.kalshi.candles import KalshiCandleNormalizer
from btcupdown.sources.kalshi.market_list import KalshiMarketLister
from btcupdown.sources.kalshi.market_row import KalshiMarketMapper
from btcupdown.storage.parquet_store import ParquetTableStore
from btcupdown.storage.progress_log import FailureLog
from btcupdown.storage.schemas import KALSHI_CANDLES, KALSHI_MARKETS


class KalshiCollectJob:
    """Store KXBTC15M markets and one-minute candles.

    Live markets are those settled at or after the cutoff.
    Historical markets are those settled before the cutoff.
    A tier that cannot overlap the window is not requested.
    Pages arrive newest first. Paging stops when a page is older than the window.
    max_markets caps candle downloads. The market file still receives the window.
    """

    def __init__(
        self,
        client: RetryingJsonClient,
        paths: ProjectPaths,
        log,
        store: ParquetTableStore | None = None,
    ) -> None:
        self._client = client
        self._paths = paths
        self._log = log
        self._store = store or ParquetTableStore()
        self._lister = KalshiMarketLister(client)
        self._mapper = KalshiMarketMapper()
        self._candles = KalshiCandleNormalizer()
        self._failures = FailureLog(paths.failures)

    def run(self, window: UtcDateWindow, max_markets: int) -> CollectResult:
        """Collect the window and return candle write counts."""
        cutoff = self._load_cutoff()
        self._log.info(f"kalshi cutoff {cutoff.isoformat()}")
        rows = self._markets_in_window(window, cutoff)
        if rows:
            path = self._paths.kalshi_markets / "markets.parquet"
            self._store.merge_by_key(path, rows, KALSHI_MARKETS, "ticker")
        sample = sorted(rows, key=lambda row: row["close_time_unix"], reverse=True)
        if max_markets > 0:
            sample = sample[:max_markets]
        self._log.info(
            f"kalshi markets in range: {len(rows)}; candles for {len(sample)}"
        )
        result = CollectResult()
        for market in sample:
            self._one_candle_file(market, result)
        return result

    def _markets_in_window(self, window: UtcDateWindow, cutoff: datetime) -> list[dict]:
        """Read live and historical pages that overlap the window."""
        found: list[dict] = []
        # A market that settles on the cutoff instant can sit on the live side.
        if window.end_exclusive >= cutoff:
            found.extend(self._tier(window, historical=False, source_tier="live"))
        if window.start < cutoff:
            found.extend(
                self._tier(window, historical=True, source_tier="historical")
            )
        # Historical rows are added second, so they replace a live duplicate.
        # The market that closes on the cutoff instant is on the live list only.
        by_ticker = {row["ticker"]: row for row in found}
        return [by_ticker[ticker] for ticker in sorted(by_ticker)]

    def _tier(self, window: UtcDateWindow, historical: bool, source_tier: str) -> list[dict]:
        """Page one tier until the page is older than the window."""
        found: list[dict] = []
        for page in self._lister.iter_pages(historical):
            closes: list[datetime] = []
            for raw in page:
                row = self._safe_row(raw, source_tier)
                if row is None:
                    continue
                close = parse_iso_utc(row["close_time_iso"])
                closes.append(close)
                if window.classify(close) == "inside":
                    found.append(row)
            if not closes or min(closes) <= window.start:
                break
        self._log.info(f"kalshi {source_tier} kept {len(found)}")
        return found

    def _safe_row(self, raw: dict, source_tier: str) -> dict | None:
        """Map one market and skip a bad payload."""
        try:
            return self._mapper.to_row(raw, source_tier)
        except (KeyError, TypeError, ValueError) as exc:
            self._log.info(f"skip kalshi market: {exc}")
            return None

    def _one_candle_file(self, market: dict, result: CollectResult) -> None:
        """Write candles for one ticker unless the file already exists."""
        day = datetime.fromtimestamp(
            market["close_time_unix"], tz=timezone.utc
        ).date()
        path = (
            self._paths.kalshi_candles
            / f"date={day.isoformat()}"
            / f"{market['ticker']}.parquet"
        )
        if path.exists():
            result.skipped += 1
            self._log.info(f"kalshi candles {market['ticker']} already stored")
            return
        try:
            candles = self._fetch_candles(market)
            rows = [
                self._candles.from_api(market["ticker"], candle) for candle in candles
            ]
        except Exception as exc:
            result.failed += 1
            self._failures.add(market["ticker"], str(exc))
            self._log.info(f"kalshi candles {market['ticker']} failed: {exc}")
            return
        if not rows:
            result.failed += 1
            self._failures.add(market["ticker"], "no candles")
            self._log.info(f"kalshi candles {market['ticker']} returned no rows")
            return
        self._store.write(path, rows, KALSHI_CANDLES)
        result.written += 1
        self._log.info(f"kalshi candles {market['ticker']} rows={len(rows)}")

    def _fetch_candles(self, market: dict) -> list[dict]:
        """Read candles from the market tier, then from the other tier."""
        primary = self._request_candles(
            market["ticker"],
            market["source_tier"],
            market["open_time_unix"],
            market["close_time_unix"],
        )
        if primary:
            return primary
        other = "historical" if market["source_tier"] == "live" else "live"
        return self._request_candles(
            market["ticker"],
            other,
            market["open_time_unix"],
            market["close_time_unix"],
        )

    def _request_candles(
        self,
        ticker: str,
        source_tier: str,
        start_unix: int,
        end_unix: int,
    ) -> list[dict]:
        """GET one candle route. A 404 returns an empty list."""
        if source_tier == "historical":
            url = f"{KALSHI_BASE}/historical/markets/{ticker}/candlesticks"
        else:
            url = f"{KALSHI_BASE}/series/{KALSHI_SERIES}/markets/{ticker}/candlesticks"
        params = {
            "start_ts": str(start_unix),
            "end_ts": str(end_unix),
            "period_interval": "1",
        }
        try:
            payload = self._client.get_json(url, params)
        except MissingResource:
            return []
        if not isinstance(payload, dict):
            return []
        return payload.get("candlesticks") or []

    def _load_cutoff(self) -> datetime:
        """Read market_settled_ts from the cutoff endpoint."""
        payload = self._client.get_json(f"{KALSHI_BASE}/historical/cutoff")
        if not isinstance(payload, dict):
            raise RuntimeError("Kalshi cutoff response is not an object")
        return parse_iso_utc(payload["market_settled_ts"])
