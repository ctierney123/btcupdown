"""Page Kalshi market lists."""

from collections.abc import Iterator

from btcupdown.config import KALSHI_BASE, KALSHI_SERIES
from btcupdown.http.json_client import RetryingJsonClient


class KalshiMarketLister:
    """Yield pages of KXBTC15M markets.

    historical True reads /historical/markets.
    historical False reads /markets with status=settled.
    The caller stops paging. This class only follows the cursor.
    """

    def __init__(self, client: RetryingJsonClient) -> None:
        self._client = client

    def iter_pages(self, historical: bool) -> Iterator[list[dict]]:
        """Yield each page of market objects."""
        cursor = ""
        seen: set[str] = set()
        while True:
            payload = self._fetch(historical, cursor)
            markets = payload.get("markets") or []
            if not markets:
                return
            yield markets
            cursor = str(payload.get("cursor") or "")
            if not cursor or cursor in seen:
                return
            seen.add(cursor)

    def _fetch(self, historical: bool, cursor: str) -> dict:
        """Request one page."""
        params = {"series_ticker": KALSHI_SERIES, "limit": "200"}
        if cursor:
            params["cursor"] = cursor
        if historical:
            url = f"{KALSHI_BASE}/historical/markets"
        else:
            params["status"] = "settled"
            url = f"{KALSHI_BASE}/markets"
        payload = self._client.get_json(url, params)
        if not isinstance(payload, dict):
            raise RuntimeError("Kalshi market list returned a list")
        return payload
