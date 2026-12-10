"""Normalize Kalshi candlesticks from both API tiers."""

from btcupdown.parse.numbers import LooseNumber


class KalshiCandleNormalizer:
    """Convert one candle object into the stored schema.

    Live candles name prices with a _dollars suffix.
    Archived candles use the bare name.
    Both values are dollar strings.
    The normalizer reads the _dollars field when it is present.
    """

    def __init__(self) -> None:
        self._numbers = LooseNumber()

    def from_api(self, ticker: str, candle: dict) -> dict:
        """Return one candle row."""
        price = candle.get("price") or {}
        yes_bid = candle.get("yes_bid") or {}
        yes_ask = candle.get("yes_ask") or {}
        return {
            "ticker": ticker,
            "end_period_unix": int(candle["end_period_ts"]),
            "price_open": self._pick(price, "open"),
            "price_high": self._pick(price, "high"),
            "price_low": self._pick(price, "low"),
            "price_close": self._pick(price, "close"),
            "price_mean": self._pick(price, "mean"),
            "yes_bid_open": self._pick(yes_bid, "open"),
            "yes_bid_close": self._pick(yes_bid, "close"),
            "yes_ask_open": self._pick(yes_ask, "open"),
            "yes_ask_close": self._pick(yes_ask, "close"),
            "volume": self._first(candle, "volume_fp", "volume"),
            "open_interest": self._first(candle, "open_interest_fp", "open_interest"),
        }

    def _pick(self, block: dict, name: str) -> float | None:
        """Read name_dollars, then name."""
        dollars_name = f"{name}_dollars"
        if block.get(dollars_name) not in (None, ""):
            return self._numbers.as_float(block.get(dollars_name))
        return self._numbers.as_float(block.get(name))

    def _first(self, candle: dict, primary: str, fallback: str) -> float | None:
        """Read the first present volume-style field."""
        value = self._numbers.as_float(candle.get(primary))
        if value is not None:
            return value
        return self._numbers.as_float(candle.get(fallback))
