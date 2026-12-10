"""Tests for parsers that do not call the network."""

import unittest
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from btcupdown.config import POLYMARKET_SERIES
from btcupdown.parse.time_units import EpochUnit, UtcDateWindow
from btcupdown.sources.binance.checksum import Sha256FileCheck
from btcupdown.sources.binance.csv_ticks import AggTradeZipScanner
from btcupdown.sources.binance.second_bars import OneSecondBarBuilder
from btcupdown.sources.kalshi.candles import KalshiCandleNormalizer
from btcupdown.sources.kalshi.market_row import KalshiMarketMapper
from btcupdown.sources.polymarket.catalog import prefer_ascending
from btcupdown.sources.polymarket.market_row import PolymarketMarketMapper
from btcupdown.sources.polymarket.trade_roles import LiquidityRoleLabeler


class EpochUnitTests(unittest.TestCase):
    """Binance timestamp units."""

    def test_microseconds_become_seconds(self) -> None:
        """A 16-digit spot timestamp from 2025 onward is microseconds."""
        unit = EpochUnit()
        self.assertEqual(unit.to_seconds(1_736_035_200_000_000), 1_736_035_200)

    def test_milliseconds_become_seconds(self) -> None:
        """A 13-digit timestamp is milliseconds."""
        unit = EpochUnit()
        self.assertEqual(unit.to_seconds(1_736_035_200_000), 1_736_035_200)


class BarTests(unittest.TestCase):
    """One-second signed bars."""

    def test_buyer_maker_is_a_sell(self) -> None:
        """The buyer-is-maker flag means the taker sold."""
        builder = OneSecondBarBuilder()
        builder.add(100, 10.0, 2.0, buyer_is_maker=False)
        builder.add(100, 12.0, 1.0, buyer_is_maker=True)
        builder.add(100, 9.0, 1.0, buyer_is_maker=False)
        row = builder.to_rows()[0]
        self.assertEqual(row["open"], 10.0)
        self.assertEqual(row["high"], 12.0)
        self.assertEqual(row["low"], 9.0)
        self.assertEqual(row["close"], 9.0)
        self.assertEqual(row["buy_base_qty"], 3.0)
        self.assertEqual(row["sell_base_qty"], 1.0)
        self.assertEqual(row["signed_base_qty"], 2.0)
        self.assertEqual(row["trade_count"], 3)

    def test_zip_skips_header_and_uses_microseconds(self) -> None:
        """A header row is ignored and a microsecond stamp lands on the right second."""
        header = "agg_trade_id,price,quantity,first,last,timestamp,maker,best\n"
        row = "1,100.5,0.25,1,1,1736035201123456,False,True\n"
        with TemporaryDirectory() as temp:
            zip_path = Path(temp) / "sample.zip"
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("BTCUSDT-aggTrades.csv", header + row)
            scanner = AggTradeZipScanner()
            scanner.scan(zip_path)
            rows = scanner.builder.to_rows()
        self.assertEqual(scanner.bad_rows, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["second_unix"], 1_736_035_201)
        self.assertEqual(rows[0]["signed_base_qty"], 0.25)


class ChecksumTests(unittest.TestCase):
    """SHA-256 sidecar text."""

    def test_digest_matches_sidecar(self) -> None:
        """The first token of the sidecar is the digest."""
        checker = Sha256FileCheck()
        with TemporaryDirectory() as temp:
            path = Path(temp) / "sample.bin"
            path.write_bytes(b"abc")
            digest = checker.digest(path)
            self.assertTrue(checker.matches(path, f"{digest}  sample.bin"))

    def test_empty_sidecar_raises(self) -> None:
        """An empty sidecar is not a valid digest."""
        with self.assertRaises(ValueError):
            Sha256FileCheck().hash_text("  \n")


class WindowTests(unittest.TestCase):
    """UTC date windows and walk direction."""

    def test_midnight_expiry_belongs_to_the_day_that_just_ended(self) -> None:
        """An expiry at 00:00 UTC is the last contract of the previous date."""
        window = UtcDateWindow(date(2026, 12, 6), date(2026, 12, 6))
        start_midnight = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
        first = datetime(2026, 12, 6, 0, 5, tzinfo=timezone.utc)
        last = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)
        after = datetime(2026, 12, 7, 0, 5, tzinfo=timezone.utc)
        self.assertEqual(window.classify(start_midnight), "before")
        self.assertEqual(window.classify(first), "inside")
        self.assertEqual(window.classify(last), "inside")
        self.assertEqual(window.classify(after), "after")

    def test_recent_window_walks_backward(self) -> None:
        """A window near today is closer to now than to the series origin."""
        window = UtcDateWindow(date(2026, 12, 6), date(2026, 12, 6))
        ascending = prefer_ascending(
            POLYMARKET_SERIES["5m"], window, date(2026, 12, 7)
        )
        self.assertFalse(ascending)

    def test_february_window_walks_forward(self) -> None:
        """February 2026 is closer to the 5-minute origin than to December 2026."""
        window = UtcDateWindow(date(2026, 2, 12), date(2026, 2, 12))
        ascending = prefer_ascending(
            POLYMARKET_SERIES["5m"], window, date(2026, 12, 6)
        )
        self.assertTrue(ascending)


class PolymarketRowTests(unittest.TestCase):
    """Gamma JSON-string fields."""

    def test_winner_and_tokens_follow_outcome_names(self) -> None:
        """Up and Down are read by name from the JSON strings."""
        event = {
            "slug": "btc-updown-5m-100",
            "markets": [
                {
                    "conditionId": "0xABC",
                    "eventStartTime": "2026-12-06T00:00:00Z",
                    "endDate": "2026-12-06T00:05:00Z",
                    "closed": True,
                    "outcomes": "[\"Down\", \"Up\"]",
                    "outcomePrices": "[\"0\", \"1\"]",
                    "clobTokenIds": "[\"down-token\", \"up-token\"]",
                    "volume": "10.5",
                    "resolutionSource": "https://data.chain.link/streams/btc-usd",
                }
            ],
        }
        row = PolymarketMarketMapper().to_row(event, POLYMARKET_SERIES["5m"])
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["winner"], "Up")
        self.assertEqual(row["up_token_id"], "up-token")
        self.assertEqual(row["down_token_id"], "down-token")
        self.assertEqual(row["condition_id"], "0xabc")
        expected_end = int(datetime(2026, 12, 6, 0, 5, tzinfo=timezone.utc).timestamp())
        self.assertEqual(row["event_end_unix"], expected_end)


class KalshiRowTests(unittest.TestCase):
    """Kalshi field names from both tiers."""

    def test_yes_is_up_and_spot_move_uses_both_number_types(self) -> None:
        """A yes result is up. The strike may be a float and the close a string."""
        raw = {
            "ticker": "KXBTC15M-26DEC061915-15",
            "event_ticker": "KXBTC15M-26DEC061915",
            "open_time": "2026-12-07T00:00:00Z",
            "close_time": "2026-12-07T00:15:00Z",
            "status": "finalized",
            "result": "yes",
            "floor_strike": 100.0,
            "expiration_value": "101.5",
            "volume_fp": "10",
            "open_interest_fp": "1",
            "settlement_ts": "2026-12-07T00:15:04Z",
        }
        row = KalshiMarketMapper().to_row(raw, "live")
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["direction"], "up")
        self.assertEqual(row["spot_move"], 1.5)

    def test_live_and_archived_candle_names(self) -> None:
        """_dollars fields and bare fields both become floats."""
        normalizer = KalshiCandleNormalizer()
        live = normalizer.from_api(
            "T",
            {
                "end_period_ts": 10,
                "price": {"close_dollars": "0.4700", "open_dollars": "0.4600"},
                "yes_bid": {"open_dollars": "0.4500", "close_dollars": "0.4600"},
                "yes_ask": {"open_dollars": "0.4700", "close_dollars": "0.4800"},
                "volume_fp": "5",
                "open_interest_fp": "2",
            },
        )
        old = normalizer.from_api(
            "T",
            {
                "end_period_ts": 20,
                "price": {"close": "0.3700"},
                "yes_bid": {},
                "yes_ask": {},
                "volume": "9",
                "open_interest": "3",
            },
        )
        self.assertEqual(live["price_close"], 0.47)
        self.assertEqual(live["volume"], 5.0)
        self.assertEqual(old["price_close"], 0.37)
        self.assertEqual(old["volume"], 9.0)


class RoleTests(unittest.TestCase):
    """Taker and maker labeling."""

    def test_same_transaction_keeps_one_taker_and_one_maker(self) -> None:
        """The taker wallet is not copied again from the both-sides list."""
        taker = [
            {
                "transaction_hash": "0x1",
                "proxy_wallet": "0xaaa",
                "liquidity_role": "",
            }
        ]
        both = [
            {
                "transaction_hash": "0x1",
                "proxy_wallet": "0xaaa",
                "liquidity_role": "",
            },
            {
                "transaction_hash": "0x1",
                "proxy_wallet": "0xbbb",
                "liquidity_role": "",
            },
        ]
        rows = LiquidityRoleLabeler().label(taker, both)
        roles = {(row["proxy_wallet"], row["liquidity_role"]) for row in rows}
        self.assertEqual(roles, {("0xaaa", "taker"), ("0xbbb", "maker")})


if __name__ == "__main__":
    unittest.main()
