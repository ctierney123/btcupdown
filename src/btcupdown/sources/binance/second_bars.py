"""Build one-second signed order-flow bars."""


class SecondBarState:
    """Accumulate trades that share one UTC second.

    The first trade sets the open.
    Later trades update the high, the low, and the close.
    A buyer-is-maker trade is a taker sell.
    Signed quantity is taker-buy quantity minus taker-sell quantity.
    """

    def __init__(self) -> None:
        self.open: float | None = None
        self.high: float | None = None
        self.low: float | None = None
        self.close: float | None = None
        self.buy_base = 0.0
        self.sell_base = 0.0
        self.buy_quote = 0.0
        self.sell_quote = 0.0
        self.trades = 0

    def add(self, price: float, quantity: float, buyer_is_maker: bool) -> None:
        """Add one aggregate trade to this second."""
        self._update_prices(price)
        quote = price * quantity
        if buyer_is_maker:
            self.sell_base += quantity
            self.sell_quote += quote
        else:
            self.buy_base += quantity
            self.buy_quote += quote
        self.trades += 1

    def to_row(self, second_unix: int) -> dict:
        """Return one bar dict for the parquet schema."""
        base = self.buy_base + self.sell_base
        quote = self.buy_quote + self.sell_quote
        vwap = quote / base if base else float(self.close or 0.0)
        signed = self.buy_base - self.sell_base
        return {
            "second_unix": second_unix,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "vwap": round(vwap, 8),
            "buy_base_qty": round(self.buy_base, 8),
            "sell_base_qty": round(self.sell_base, 8),
            "signed_base_qty": round(signed, 8),
            "buy_quote_qty": round(self.buy_quote, 8),
            "sell_quote_qty": round(self.sell_quote, 8),
            "trade_count": self.trades,
        }

    def _update_prices(self, price: float) -> None:
        """Set the open on the first trade and extend the range after that."""
        if self.open is None:
            self.open = price
            self.high = price
            self.low = price
        elif price > self.high:
            self.high = price
        elif price < self.low:
            self.low = price
        self.close = price


class OneSecondBarBuilder:
    """Group trades into UTC one-second bars.

    A second with no trades is omitted.
    drain_before removes finished seconds and keeps the current second.
    """

    def __init__(self) -> None:
        self._bars: dict[int, SecondBarState] = {}

    def add(
        self,
        second_unix: int,
        price: float,
        quantity: float,
        buyer_is_maker: bool,
    ) -> None:
        """Add one trade to the bar at second_unix."""
        state = self._bars.get(second_unix)
        if state is None:
            state = SecondBarState()
            self._bars[second_unix] = state
        state.add(price, quantity, buyer_is_maker)

    def to_rows(self) -> list[dict]:
        """Return every bar, ordered by time."""
        return [self._bars[second].to_row(second) for second in sorted(self._bars)]

    def drain_before(self, second_unix: int) -> list[dict]:
        """Remove bars older than second_unix and return them in time order."""
        ready = sorted(second for second in self._bars if second < second_unix)
        rows = [self._bars.pop(second).to_row(second) for second in ready]
        return rows
