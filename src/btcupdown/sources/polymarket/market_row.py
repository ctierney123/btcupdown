"""Map a Gamma event into one market row."""

from datetime import timedelta

from btcupdown.config import PolymarketSeriesSpec
from btcupdown.parse.json_text import JsonText
from btcupdown.parse.numbers import LooseNumber
from btcupdown.parse.time_units import parse_iso_utc, to_unix_seconds


class PolymarketMarketMapper:
    """Convert one Gamma event into the market schema.

    The event carries one BTC up/down market.
    Token ids are joined by outcome name, not by list position.
    A winner is the outcome whose price is at least 0.99.
    The slug stored here is the slug Gamma returned.
    """

    def __init__(self) -> None:
        self._json = JsonText()
        self._numbers = LooseNumber()

    def to_row(self, event: dict, spec: PolymarketSeriesSpec) -> dict | None:
        """Return a market row, or None when the event has no market."""
        markets = event.get("markets") or []
        if not markets:
            return None
        market = markets[0]
        start, end = self._bounds(market, spec.window_seconds)
        outcomes = [str(item) for item in self._json.as_list(market.get("outcomes"))]
        prices = self._json.as_list(market.get("outcomePrices"))
        tokens = [str(item) for item in self._json.as_list(market.get("clobTokenIds"))]
        price_by_name = self._by_name(outcomes, prices)
        token_by_name = self._by_name(outcomes, tokens)
        return {
            "horizon": spec.horizon,
            "slug": str(event.get("slug") or market.get("slug") or ""),
            "condition_id": str(market.get("conditionId") or "").lower(),
            "event_start_iso": start.isoformat(),
            "event_end_iso": end.isoformat(),
            "event_start_unix": to_unix_seconds(start),
            "event_end_unix": to_unix_seconds(end),
            "closed": bool(market.get("closed")),
            "winner": self._winner(price_by_name),
            "up_price": self._numbers.as_float(price_by_name.get("Up")),
            "down_price": self._numbers.as_float(price_by_name.get("Down")),
            "volume": self._numbers.as_float(market.get("volume")),
            "up_token_id": token_by_name.get("Up") or "",
            "down_token_id": token_by_name.get("Down") or "",
            "resolution_source": str(market.get("resolutionSource") or ""),
        }

    def _bounds(self, market: dict, window_seconds: int):
        """Return the UTC start and end of the contract window.

        eventStartTime is the window open.
        endDate is the window close.
        When the start field is missing, the start is the end minus the horizon.
        """
        end = parse_iso_utc(market["endDate"])
        raw_start = market.get("eventStartTime")
        if raw_start:
            return parse_iso_utc(raw_start), end
        return end - timedelta(seconds=window_seconds), end

    def _winner(self, price_by_name: dict[str, object]) -> str | None:
        """Return the settled outcome, or None when the market is not settled."""
        winners: list[str] = []
        for name, raw_price in price_by_name.items():
            price = self._numbers.as_float(raw_price)
            if price is not None and price >= 0.99:
                winners.append(name)
        if len(winners) == 1:
            return winners[0]
        return None

    def _by_name(self, names: list[str], values: list) -> dict[str, object]:
        """Pair outcome names with a parallel list."""
        return dict(zip(names, values))
