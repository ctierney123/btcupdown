"""Record live Binance aggregate trades and best bid/ask."""

import asyncio
import json
import time
from pathlib import Path

from btcupdown.config import BINANCE_WS, ProjectPaths
from btcupdown.parse.time_units import EpochUnit
from btcupdown.sources.binance.second_bars import OneSecondBarBuilder
from btcupdown.storage.parquet_store import ParquetAppender
from btcupdown.storage.schemas import BINANCE_BOOK_SECONDS, BINANCE_SECOND_BARS


class BookSecondState:
    """Hold the last best bid and ask seen in one second.

    A bookTicker message has no exchange timestamp.
    The second comes from the local clock at receipt.
    """

    def __init__(self) -> None:
        self.bid_price = 0.0
        self.bid_qty = 0.0
        self.ask_price = 0.0
        self.ask_qty = 0.0

    def update(self, bid_price: float, bid_qty: float, ask_price: float, ask_qty: float) -> None:
        """Replace the quote with the latest message."""
        self.bid_price = bid_price
        self.bid_qty = bid_qty
        self.ask_price = ask_price
        self.ask_qty = ask_qty

    def to_row(self, second_unix: int) -> dict:
        """Return one book row. time_source marks the local clock."""
        return {
            "second_unix": second_unix,
            "bid_price": self.bid_price,
            "bid_qty": self.bid_qty,
            "ask_price": self.ask_price,
            "ask_qty": self.ask_qty,
            "mid": (self.bid_price + self.ask_price) / 2.0,
            "spread": self.ask_price - self.bid_price,
            "time_source": "local_receipt",
        }


class BinanceLiveRecorder:
    """Subscribe to the public BTCUSDT trade and book streams.

    Aggregate-trade bars use the exchange timestamp.
    Book rows use the local receipt second.
    seconds above zero stops the capture at that limit.
    seconds of zero runs until the task is cancelled.
    """

    def __init__(self, paths: ProjectPaths, log) -> None:
        self._paths = paths
        self._log = log
        self._bars = OneSecondBarBuilder()
        self._books: dict[int, BookSecondState] = {}
        self._units = EpochUnit()
        self._bad_messages = 0
        self._agg_writer: ParquetAppender | None = None
        self._book_writer: ParquetAppender | None = None

    async def run(self, seconds: int) -> None:
        """Connect, record, and close the parquet writers."""
        session_dir = self._open_session()
        self._log.info(f"live binance writing {session_dir}")
        try:
            await self._run_for(seconds)
        except TimeoutError:
            self._log.info("live capture reached the time limit")
        finally:
            self._flush_finished(10**12)
            self._close_writers()
            self._log.info(f"live binance bad_messages={self._bad_messages}")

    async def _run_for(self, seconds: int) -> None:
        """Apply the optional time limit around the socket loop."""
        if seconds > 0:
            async with asyncio.timeout(seconds):
                await self._listen()
            return
        await self._listen()

    async def _listen(self) -> None:
        """Read the combined stream until cancelled or the time limit."""
        import websockets

        async with websockets.connect(BINANCE_WS, ping_interval=20) as socket:
            async for raw in socket:
                self._handle(raw)
                self._flush_finished(int(time.time()))

    def _handle(self, raw: str) -> None:
        """Parse one websocket message. A bad message is counted."""
        try:
            payload = json.loads(raw)
            self._dispatch(payload)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            self._bad_messages += 1

    def _dispatch(self, payload: dict) -> None:
        """Route a combined-stream message to the trade or book handler."""
        stream = str(payload.get("stream") or "")
        data = payload.get("data") or payload
        if stream.endswith("@aggTrade") or data.get("e") == "aggTrade":
            self._on_agg(data)
            return
        if stream.endswith("@bookTicker") or "b" in data and "a" in data:
            self._on_book(data)

    def _on_agg(self, data: dict) -> None:
        """Add one aggregate trade.

        The websocket sends exchange time in milliseconds.
        EpochUnit also accepts microseconds, which the daily files use.
        """
        second = self._units.to_seconds(int(data["T"]))
        self._bars.add(second, float(data["p"]), float(data["q"]), bool(data["m"]))

    def _on_book(self, data: dict) -> None:
        """Store the latest quote on the local second."""
        second = int(time.time())
        state = self._books.get(second)
        if state is None:
            state = BookSecondState()
            self._books[second] = state
        state.update(float(data["b"]), float(data["B"]), float(data["a"]), float(data["A"]))

    def _flush_finished(self, now_second: int) -> None:
        """Write seconds that can no longer receive an update."""
        if self._agg_writer is not None:
            self._agg_writer.write(self._bars.drain_before(now_second))
        ready = sorted(second for second in self._books if second < now_second)
        rows = [self._books.pop(second).to_row(second) for second in ready]
        if self._book_writer is not None:
            self._book_writer.write(rows)

    def _open_session(self) -> Path:
        """Create the session directory and the two writers."""
        session_dir = self._paths.binance_live / f"session-{int(time.time())}"
        session_dir.mkdir(parents=True, exist_ok=True)
        self._agg_writer = ParquetAppender(session_dir / "agg_1s.parquet", BINANCE_SECOND_BARS)
        self._book_writer = ParquetAppender(session_dir / "book_1s.parquet", BINANCE_BOOK_SECONDS)
        return session_dir

    def _close_writers(self) -> None:
        """Close both writers."""
        if self._agg_writer is not None:
            self._agg_writer.close()
        if self._book_writer is not None:
            self._book_writer.close()
