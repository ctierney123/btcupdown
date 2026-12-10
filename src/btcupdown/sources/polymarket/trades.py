"""Download Polymarket fills for markets that are already catalogued."""

from datetime import datetime, timezone

from btcupdown.config import POLYMARKET_DATA_BASE, ProjectPaths
from btcupdown.http.json_client import RetryingJsonClient
from btcupdown.pipeline.result import CollectResult
from btcupdown.sources.polymarket.trade_roles import LiquidityRoleLabeler
from btcupdown.storage.parquet_store import ParquetTableStore
from btcupdown.storage.progress_log import CompletedKeyLog, FailureLog
from btcupdown.storage.schemas import POLYMARKET_TRADES


class PolymarketTradePager:
    """Read every trade page for one condition id.

    The first request sets limit to 1000.
    Later requests send the cursor from pagination.next_cursor.
    A repeated cursor stops the walk with an error.
    """

    def __init__(self, client: RetryingJsonClient) -> None:
        self._client = client

    def fetch(self, condition_id: str, taker_only: bool) -> list[dict]:
        """Return the raw trade objects for one market."""
        rows: list[dict] = []
        cursor: str | None = None
        seen: set[str] = set()
        first_page = True
        while True:
            params: dict[str, str] = {
                "condition": condition_id,
                "taker_only": "true" if taker_only else "false",
            }
            if first_page:
                params["limit"] = "1000"
                first_page = False
            if cursor:
                params["cursor"] = cursor
            payload = self._client.get_json(f"{POLYMARKET_DATA_BASE}/v2/trades", params)
            if not isinstance(payload, dict):
                raise RuntimeError("trade response is not an object")
            rows.extend(payload.get("data") or [])
            page = payload.get("pagination") or {}
            cursor = page.get("next_cursor")
            if not page.get("has_more") or not cursor:
                return rows
            if cursor in seen:
                raise RuntimeError(f"trade cursor repeated for {condition_id}")
            seen.add(cursor)


class PolymarketTradeMapper:
    """Copy the trade fields this project stores.

    Profile name, biography, and image fields are left out.
    The wallet id is proxy_wallet.
    """

    def from_api(self, raw: dict, market: dict) -> dict | None:
        """Return one trade row, or None when the wallet is missing."""
        wallet = raw.get("proxy_wallet")
        if not wallet:
            return None
        condition_id = str(raw.get("condition_id") or market["condition_id"]).lower()
        return {
            "horizon": market["horizon"],
            "slug": market["slug"],
            "condition_id": condition_id,
            "timestamp": int(raw["timestamp"]),
            "proxy_wallet": wallet,
            "side": raw.get("side") or "",
            "outcome": raw.get("outcome") or "",
            "outcome_index": int(raw.get("outcome_index") or 0),
            "price": float(raw["price"]),
            "size": float(raw["size"]),
            "token_id": str(raw.get("token_id") or ""),
            "transaction_hash": raw.get("transaction_hash") or "",
            "liquidity_role": "",
        }


class PolymarketTradeCollector:
    """Write one parquet file per market slug.

    A slug in the completion log is skipped when its mode already matches.
    taker mode stores aggressor rows only.
    both mode also stores the resting wallets.
    """

    def __init__(
        self,
        client: RetryingJsonClient,
        paths: ProjectPaths,
        log,
        store: ParquetTableStore | None = None,
    ) -> None:
        self._pager = PolymarketTradePager(client)
        self._mapper = PolymarketTradeMapper()
        self._labeler = LiquidityRoleLabeler()
        self._paths = paths
        self._log = log
        self._store = store or ParquetTableStore()
        self._failures = FailureLog(paths.failures)

    def collect(
        self,
        markets: list[dict],
        include_makers: bool,
        max_markets: int,
    ) -> CollectResult:
        """Fetch trades for the newest markets in the list, up to max_markets."""
        result = CollectResult()
        mode = "both" if include_makers else "taker"
        selected = sorted(markets, key=lambda row: row["event_end_unix"], reverse=True)
        if max_markets > 0:
            selected = selected[:max_markets]
        if not selected:
            return result
        horizon = selected[0]["horizon"]
        completed = CompletedKeyLog(
            self._paths.polymarket_trades / f"horizon={horizon}" / "_completed.tsv"
        )
        for market in selected:
            self._one_market(market, include_makers, mode, completed, result)
        return result

    def _one_market(
        self,
        market: dict,
        include_makers: bool,
        mode: str,
        completed: CompletedKeyLog,
        result: CollectResult,
    ) -> None:
        """Fetch one market or record the failure."""
        slug = market["slug"]
        if completed.covers(slug, mode):
            result.skipped += 1
            self._log.info(f"polymarket trades {slug} already stored")
            return
        if not market.get("condition_id"):
            result.failed += 1
            self._failures.add(slug, "missing condition id")
            return
        try:
            rows = self._fetch(market, include_makers)
            self._write(market, rows)
            completed.mark(slug, mode)
        except Exception as exc:
            result.failed += 1
            self._failures.add(slug, str(exc))
            self._log.info(f"polymarket trades {slug} failed: {exc}")
            return
        result.written += 1
        self._log.info(f"polymarket trades {slug} rows={len(rows)}")

    def _fetch(self, market: dict, include_makers: bool) -> list[dict]:
        """Page the taker tape, and page makers when requested."""
        taker_rows = self._map_all(
            self._pager.fetch(market["condition_id"], taker_only=True),
            market,
        )
        other_rows = None
        if include_makers:
            other_rows = self._map_all(
                self._pager.fetch(market["condition_id"], taker_only=False),
                market,
            )
        return self._labeler.label(taker_rows, other_rows)

    def _map_all(self, raw_rows: list[dict], market: dict) -> list[dict]:
        """Map raw trades and drop rows with no wallet."""
        mapped: list[dict] = []
        for raw in raw_rows:
            row = self._mapper.from_api(raw, market)
            if row is not None:
                mapped.append(row)
        return mapped

    def _write(self, market: dict, rows: list[dict]) -> None:
        """Write the market file. An empty tape still counts as complete."""
        if not rows:
            return
        day = datetime.fromtimestamp(
            market["event_end_unix"], tz=timezone.utc
        ).date()
        path = (
            self._paths.polymarket_trades
            / f"horizon={market['horizon']}"
            / f"date={day.isoformat()}"
            / f"{market['slug']}.parquet"
        )
        self._store.write(path, rows, POLYMARKET_TRADES)
