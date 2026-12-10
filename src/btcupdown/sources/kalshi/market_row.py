"""Map one Kalshi market payload into the stored schema."""

from btcupdown.parse.numbers import LooseNumber
from btcupdown.parse.time_units import parse_iso_utc, to_unix_seconds


class KalshiMarketMapper:
    """Convert a Kalshi market object into one row.

    Yes means the close average finished at or above the open average.
    direction stores that as up or down.
    spot_move is the close average minus the open average.
    source_tier is live or historical.
    """

    def __init__(self) -> None:
        self._numbers = LooseNumber()

    def to_row(self, market: dict, source_tier: str) -> dict | None:
        """Return a row for a KXBTC15M market, or None for any other ticker."""
        ticker = str(market.get("ticker") or "")
        if not ticker.startswith("KXBTC15M"):
            return None
        close = parse_iso_utc(market["close_time"])
        opened = parse_iso_utc(market["open_time"])
        strike = self._numbers.as_float(market.get("floor_strike"))
        expiration = self._numbers.as_float(market.get("expiration_value"))
        result = str(market.get("result") or "")
        return {
            "ticker": ticker,
            "event_ticker": str(market.get("event_ticker") or ""),
            "open_time_iso": opened.isoformat(),
            "close_time_iso": close.isoformat(),
            "open_time_unix": to_unix_seconds(opened),
            "close_time_unix": to_unix_seconds(close),
            "status": str(market.get("status") or ""),
            "result": result,
            "direction": self._direction(result),
            "floor_strike": strike,
            "expiration_value": expiration,
            "spot_move": self._spot_move(strike, expiration),
            "volume": self._first_number(market, "volume_fp", "volume"),
            "open_interest": self._first_number(
                market, "open_interest_fp", "open_interest"
            ),
            "settlement_ts": str(market.get("settlement_ts") or ""),
            "source_tier": source_tier,
        }

    def _direction(self, result: str) -> str:
        """Map the Kalshi result onto up or down."""
        if result == "yes":
            return "up"
        if result == "no":
            return "down"
        return ""

    def _spot_move(self, strike: float | None, expiration: float | None) -> float | None:
        """Return the close average minus the open average."""
        if strike is None or expiration is None:
            return None
        # Strike quotes use two decimal places. Round off binary float noise.
        return round(expiration - strike, 2)

    def _first_number(self, market: dict, primary: str, fallback: str) -> float | None:
        """Read the fixed-point field, then the plain field."""
        value = self._numbers.as_float(market.get(primary))
        if value is not None:
            return value
        return self._numbers.as_float(market.get(fallback))
