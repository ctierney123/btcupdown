# Bugs and API quirks

Facts below were checked on 2026-12-06. Recheck the endpoint before you treat a later failure as a new bug.

## Polymarket Gamma keyset

- `GET /events/keyset` ignores `cursor` and `next_cursor`. The next page uses `after_cursor` set to the previous `next_cursor`.
- `offset` on `/events/keyset` returns HTTP 422. The error text says to use `/events/keyset`.
- A deep `offset` on `GET /events` returns HTTP 422 with `offset too large, use /events/keyset`.
- `limit` above 50 returns HTTP 406 unless the request sends `Accept-Encoding: gzip`. The OpenAPI spec caps `limit` at 100.
- `requests` sends gzip and decompresses the body. A raw `urllib` call does not, unless the code decompresses the body.
- Pass `closed` as the string `true` or `false`.
- `closed=false` is not "the market trading now". Checked on 2026-12-06, oldest-first `closed=false` starts at 2025-12-19 with `outcomePrices` null. Newest-first `closed=false` starts at pre-listed markets that have not ended. Use `closed=true` for history. Use a short newest-first `closed=false` scan only to catch a market that just ended.

## Polymarket trades

- Use `GET https://data-api.polymarket.com/v2/trades`.
- The condition filter parameter is `condition`.
- `taker_only=true` returns one row for the aggressor.
- `taker_only=false` returns the aggressor and the resting wallets. The payload has no role field. The same `transaction_hash` appears on each side.
- Page with `pagination.next_cursor` while `pagination.has_more` is true. The first request sets `limit` (max 1000). Later requests send the cursor.
- The default minimum size is 0.01. The docs say `filter_amount=0` does not lower that floor.

## Polymarket identifiers

- A 5-minute slug looks like `btc-updown-5m-{window_start_unix}`.
- A recent 15-minute slug looks like `btc-updown-15m-{window_start_unix}`.
- An early 15-minute slug from 2025-09 looks like `btc-up-or-down-15m-{window_start_unix}`.
- Store the slug from the API. A guessed slug misses one of those two 15-minute forms.
- `outcomes`, `outcomePrices`, and `clobTokenIds` are JSON strings, not lists.
- The human title uses US Eastern Time. `eventStartTime`, `endDate`, and the slug epoch use UTC.

## Kalshi

- The public host that answered on 2026-12-06 is `https://api.elections.kalshi.com/trade-api/v2`.
- `GET /historical/markets` without `series_ticker` returns unrelated markets.
- `series_ticker=KXBTC15M` works on both `/markets` and `/historical/markets`.
- `GET /historical/cutoff` field `market_settled_ts` was `2026-10-07T00:00:00Z`. Markets that settled before that time are on `/historical/markets`. Later markets are on `/markets`.
- The market that closes exactly at `market_settled_ts` was on the live list, not the historical list, on 2026-12-06. A window that ends on that instant has to read both tiers.
- Live candles use `close_dollars` and `volume_fp`. Archived candles use `close` and `volume`. The values are dollar strings in both cases.
- There is no `KXBTC5M` series. Kalshi BTC up/down contracts in this project are 15-minute `KXBTC15M` only.
- Candle `period_interval` accepts 1, 60, or 1440. It does not accept 15.

## Expiry dates

- A 5-minute or 15-minute contract that expires at 00:00:00 UTC is the last contract of the previous UTC date. The collectors keep an expiry when the window start is earlier and the window end midnight is equal to that expiry. Checked after the first sample on 2026-12-06 had included the 23:55-00:00 contract from the day before and dropped the last contract of the requested day.

## Binance archive

- Spot `aggTrades` timestamps from 2025-01-01 onward are microseconds. Older files use milliseconds. A value of 100 trillion or more is microseconds.
- The buyer-is-maker flag is the text `True` or `False` in the CSV.
- `bookTicker` daily files return HTTP 404. The public archive has aggregate trades and raw trades, not the order book.
- The daily zip for a UTC day appears the next day, later than midnight. On 2026-12-07 at about 01:00 UTC, `BTCUSDT-aggTrades-2026-12-06.zip` still returned HTTP 404. The 2026-12-05 zip was present. A request for the current UTC day returns 404.
- `wss://stream.binance.com` returned HTTP 451 on 2026-12-06. `wss://data-stream.binance.vision` accepted the same `btcusdt@aggTrade` and `btcusdt@bookTicker` subscription.
- The checksum file is `{zip_url}.CHECKSUM`. The first token is the SHA-256 hex digest.

## Study report prose

- Checked on 2026-12-10 against `cycles_5m.parquet`. In P3 versus the paper TWAP window, the legacy-push rate is lower in the TWAP window for 23 of 24 UTC hours. Hour 12 is higher (5.3% versus 4.9%). The sentence in `reports/manipulation_findings.html` that says the TWAP era is lower at every hour is too strong.
