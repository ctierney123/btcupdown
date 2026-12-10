"""Shared column contracts for the parquet files."""

import pyarrow as pa


# One row is one UTC second that had at least one aggregate trade.
BINANCE_SECOND_BARS = pa.schema(
    [
        ("second_unix", pa.int64()),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("vwap", pa.float64()),
        ("buy_base_qty", pa.float64()),
        ("sell_base_qty", pa.float64()),
        ("signed_base_qty", pa.float64()),
        ("buy_quote_qty", pa.float64()),
        ("sell_quote_qty", pa.float64()),
        ("trade_count", pa.int64()),
    ]
)

# Last best bid and ask seen in a local-clock second.
BINANCE_BOOK_SECONDS = pa.schema(
    [
        ("second_unix", pa.int64()),
        ("bid_price", pa.float64()),
        ("bid_qty", pa.float64()),
        ("ask_price", pa.float64()),
        ("ask_qty", pa.float64()),
        ("mid", pa.float64()),
        ("spread", pa.float64()),
        ("time_source", pa.string()),
    ]
)

POLYMARKET_MARKETS = pa.schema(
    [
        ("horizon", pa.string()),
        ("slug", pa.string()),
        ("condition_id", pa.string()),
        ("event_start_iso", pa.string()),
        ("event_end_iso", pa.string()),
        ("event_start_unix", pa.int64()),
        ("event_end_unix", pa.int64()),
        ("closed", pa.bool_()),
        ("winner", pa.string()),
        ("up_price", pa.float64()),
        ("down_price", pa.float64()),
        ("volume", pa.float64()),
        ("up_token_id", pa.string()),
        ("down_token_id", pa.string()),
        ("resolution_source", pa.string()),
    ]
)

POLYMARKET_TRADES = pa.schema(
    [
        ("horizon", pa.string()),
        ("slug", pa.string()),
        ("condition_id", pa.string()),
        ("timestamp", pa.int64()),
        ("proxy_wallet", pa.string()),
        ("side", pa.string()),
        ("outcome", pa.string()),
        ("outcome_index", pa.int64()),
        ("price", pa.float64()),
        ("size", pa.float64()),
        ("token_id", pa.string()),
        ("transaction_hash", pa.string()),
        ("liquidity_role", pa.string()),
    ]
)

KALSHI_MARKETS = pa.schema(
    [
        ("ticker", pa.string()),
        ("event_ticker", pa.string()),
        ("open_time_iso", pa.string()),
        ("close_time_iso", pa.string()),
        ("open_time_unix", pa.int64()),
        ("close_time_unix", pa.int64()),
        ("status", pa.string()),
        ("result", pa.string()),
        ("direction", pa.string()),
        ("floor_strike", pa.float64()),
        ("expiration_value", pa.float64()),
        ("spot_move", pa.float64()),
        ("volume", pa.float64()),
        ("open_interest", pa.float64()),
        ("settlement_ts", pa.string()),
        ("source_tier", pa.string()),
    ]
)

KALSHI_CANDLES = pa.schema(
    [
        ("ticker", pa.string()),
        ("end_period_unix", pa.int64()),
        ("price_open", pa.float64()),
        ("price_high", pa.float64()),
        ("price_low", pa.float64()),
        ("price_close", pa.float64()),
        ("price_mean", pa.float64()),
        ("yes_bid_open", pa.float64()),
        ("yes_bid_close", pa.float64()),
        ("yes_ask_open", pa.float64()),
        ("yes_ask_close", pa.float64()),
        ("volume", pa.float64()),
        ("open_interest", pa.float64()),
    ]
)
