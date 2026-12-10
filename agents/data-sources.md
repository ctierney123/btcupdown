# Data sources

Checked on 2026-12-06. The collectors in `src/btcupdown` read only public endpoints. They do not place orders.

The study target is the footprint in Dai, Jia, and Yu, "Settlement Manipulation in Prediction Markets" (arXiv:2606.31675, current version 2026-11-23). They measure signed Binance spot order flow around Polymarket BTC up/down expiries, and they use the Polymarket 15-minute contract as a comparison where the footprint is weak.

On 2026-12-06 the study sample was narrowed to Binance and Polymarket. Kalshi stays in the collector and is omitted from the rebuild. The panel to build is in `agents/methodologies.md` under "rebuild the paper's cycle panel." The stored files are inputs to that panel. They are not the paper's 10-second tables.

## What each source is for

| Source | Role in the project | Grain we store |
| --- | --- | --- |
| Binance spot `BTCUSDT` aggregate trades | Signed order flow around each expiry | 1-second bars |
| Polymarket BTC 5-minute and 15-minute markets | Contract clock, winner, wallet-level fills | One market row and one row per fill |
| Kalshi `KXBTC15M` | Collector only. Omitted from the study rebuild on 2026-12-06 | One market row and 1-minute candles |
| Binance `bookTicker` websocket | Best bid and ask, because no public book archive exists | Last quote in each local second |

## Binance spot

- Daily zip: `https://data.binance.vision/data/spot/daily/aggTrades/BTCUSDT/BTCUSDT-aggTrades-YYYY-MM-DD.zip`
- One day is about 70 MB compressed (2026-12-05 was 70,194,458 bytes).
- Columns, in order, when the file has no header: aggregate trade id, price, quantity, first trade id, last trade id, timestamp, buyer-is-maker, best-price match.
- Buyer-is-maker true means the taker sold. Signed quantity is buy-taker quantity minus sell-taker quantity.
- An aggregate trade merges prints that share a price and a millisecond. `trade_count` counts aggregate prints. Signed quantity is the order-flow measure.
- Signed dollar flow for one second is `buy_quote_qty - sell_quote_qty`. Sum those seconds to build the paper's 10-second bin. A missing second is zero flow.
- As of 2026-12-08 the stored days run from 2025-09-14 through 2026-12-05. That span is 448 days and has no missing date. P1 on disk is only 2025-09-14 through 2025-10-08. P2, P3, the pre-TWAP window, and the TWAP window are complete. Keep 2025-10-10 out of the intra-cycle figures.
- Output: `data/processed/binance/btcusdt_1s/date=YYYY-MM-DD/bars.parquet`.
- The raw zip stays in `data/raw/binance/aggTrades/` unless the run passes `--delete-zip`.
- A second with no trades has no row. Downstream code can treat a missing second as zero flow.

## Polymarket

- Catalog: `GET https://gamma-api.polymarket.com/events/keyset`
- Series slugs: `btc-up-or-down-5m` and `btc-up-or-down-15m`.
- The 5-minute keyset starts at 2025-12-18. The 15-minute keyset starts at 2025-09-13. Those are the first rows the API returned, not a filter in our code.
- The paper dates the five-minute launch at 2026-02-12 and the fifteen-minute launch at 2025-10-09. The API lists rows before those dates. The early 5-minute text already names the Chainlink BTC/USD stream. Filter to the paper dates at modeling time if the goal is to match the paper sample.
- Window start is `eventStartTime`. Window end is `endDate`. Both are UTC.
- Index 0 of `clobTokenIds` is Up when `outcomes` is `["Up", "Down"]`. The mapper joins token ids by outcome name.
- A winner in the stored row is the outcome whose settlement price is at least 0.99. The row stores `resolution_source`. It does not store the Chainlink open or close.
- A contract that expires at 00:00:00 UTC belongs to the previous UTC date. `--start 2026-12-06 --end 2026-12-06` keeps expiries from 2026-12-06 00:05 through 2026-12-07 00:00.
- Settlement text was read from Gamma `description` on 2026-12-08. Up wins when the end reference is greater than or equal to the start reference. Down is the other result. The source is Chainlink BTC/USD, not Binance.
- A TWAP is a time-weighted average price. Each price counts in proportion to how long it lasted. A 60-second TWAP at a boundary is that average over the 60 seconds that end at the boundary. The full-window TWAP is that average over the whole 5-minute or 15-minute title. Chainlink's exact second alignment was not checked.
- Windows that start through 2026-08-06 23:55 UTC (5-minute) and 2026-08-06 23:45 UTC (15-minute) compare the Chainlink price at the end with the price at the beginning. The stream is `https://data.chain.link/streams/btc-usd`.
- A 5-minute window that starts from 2026-08-07 00:00 UTC through 2026-08-13 23:55 UTC compares the TWAP of the titled range with the price at the beginning. The stream is `https://data.chain.link/streams/btc-usd-twap-30s-streams`.
- A 15-minute window that starts from 2026-08-07 00:00 UTC uses that same comparison. Its stream is `https://data.chain.link/streams/btc-usd-twap-60s-streams`. The checked 15-minute windows do not use the 30-second stream.
- A 5-minute window that starts from 2026-08-14 00:00 UTC through 2026-12-04 16:30 UTC uses the same range-TWAP comparison. The stream is `https://data.chain.link/streams/btc-usd-twap-60s-streams`.
- The 5-minute window that starts at 2026-12-04 16:35 UTC, and the 15-minute window that starts at 2026-12-04 16:45 UTC, compare the 60-second TWAP at the end with the 60-second TWAP at the beginning. The stream stays `btc-usd-twap-60s-streams`. Later checked windows use that sentence.
- The range-TWAP sentence does not say that the end print is a 30-second or 60-second trailing average. The stream name and the sentence name different objects. The collector does not rebuild either one.
- Analysis rule, set on 2026-12-08: each close above is its own detection problem. The early-detection test is solved once per close, with 5-minute and 15-minute kept apart. The requirement is in `agents/methodologies.md` under "keep each settlement close as its own detection problem."
- Trades: `GET https://data-api.polymarket.com/v2/trades?condition={condition_id}`.
- Each trade row keeps `proxy_wallet`, side, outcome, price, size, timestamp (unix seconds), token id, and transaction hash. Profile name and biography are not stored.
- `size` is shares. Dollar volume is `price * size`. On 2026-12-06 the taker sizes for `btc-updown-5m-1796601300` summed to that market's `volume` field, 43840.54.
- The timestamp is a whole second. The paper's fill time is the Polygon block timestamp. Equality of the two clocks was not checked on 2026-12-06. Many fills share one second, and the timestamp does not order them inside that second.
- On 2026-12-08, about 7% of taker rows in the taped part of P3 fall outside the slug window. Most of those rows are within 5 minutes before the open or 30 seconds after the close.
- As of 2026-12-08 the 5-minute catalog has 97,223 markets, from 2025-12-18 through 2026-12-07, with no rows from 2026-01-27 through 2026-02-11. The 5-minute taker files run from 2026-03-22 through 2026-12-07 (74,383 files). The 15-minute catalog has 96 markets on 2026-12-06 and 2026-12-07. The 15-minute taker store is one file.
- Default collection is the taker tape (`liquidity_role=taker`). `--include-makers` adds the other wallets on the same transaction hash.
- The condition route serves a fixed three-year window. The sample in this project sits inside that window.
- Output markets: `data/processed/polymarket/markets/horizon={5m|15m}/markets.parquet`.
- Output trades: `data/processed/polymarket/trades/horizon={5m|15m}/date=YYYY-MM-DD/{slug}.parquet`.
- Completed slugs: `data/processed/polymarket/trades/horizon={5m|15m}/_completed.tsv`.

## Kalshi

- Series ticker: `KXBTC15M`. Frequency on the series record: `fifteen_min`.
- As of 2026-12-08 the store holds 192 markets on four close dates, from 2026-10-06 through 2026-12-07. Candle files cover three of those dates. This is not a history.
- There is no Kalshi 5-minute BTC up/down series in this project. `KXBTC15M` is the 15-minute contract.
- Checked on 2026-12-08 for `KXBTC15M-26OCT081945-45` and `KXBTC15M-26DEC081230-30`. Yes wins when the simple average of the 60 CF Benchmarks BRTI prints in the minute before the close is greater than or equal to the same average in the minute before the open. The average is rounded to two decimal places. The index is BRTI, not Chainlink and not Binance.
- `floor_strike` is the open average. `expiration_value` is the close average. `spot_move` is close average minus open average. `result=yes` is stored as direction `up`.
- Live list: `GET /markets?series_ticker=KXBTC15M&status=settled`.
- Archived list: `GET /historical/markets?series_ticker=KXBTC15M`.
- Live candles: `GET /series/KXBTC15M/markets/{ticker}/candlesticks`.
- Archived candles: `GET /historical/markets/{ticker}/candlesticks`.
- Use `period_interval=1`. A 15-minute market returns 15 candles.
- Output markets: `data/processed/kalshi/markets/markets.parquet`.
- Output candles: `data/processed/kalshi/candles/date=YYYY-MM-DD/{ticker}.parquet`.

## Live book

- Stream: `wss://data-stream.binance.vision/stream?streams=btcusdt@aggTrade/btcusdt@bookTicker`.
- Aggregate trades on this socket use the exchange timestamp.
- Book rows use the local receipt clock, because a bookTicker message has no exchange time. Label in the file: `time_source=local_receipt`.
- Output: `data/processed/binance/live/session-{unix}/agg_1s.parquet` and `book_1s.parquet`.

## Paper windows

These inclusive UTC dates follow the paper's rollout periods. They are presets on the CLI. They are not hard filters inside the parsers.

| Preset | Start | End | Meaning in the paper |
| --- | --- | --- | --- |
| `p1` | 2025-07-01 | 2025-10-08 | Before the 15-minute contract |
| `p2` | 2025-10-09 | 2026-02-11 | 15-minute contract is live, 5-minute contract is not |
| `p3` | 2026-02-12 | 2026-04-08 | Main 5-minute sample |
| `pre-average` | 2026-02-12 | 2026-08-06 | Before the reported settlement-average change |
| `post-average` | 2026-08-14 | 2026-12-05 | After the 60-second average |

`post-average` ends on 2026-12-05 because that was the last full Binance daily file on the day this note was written. Extend the end date when later daily files exist.

These presets are collection windows. They are not the paper's estimation windows. The paper's pre-TWAP window is 2026-05-20 through 2026-08-06, and its TWAP window is 2026-08-14 through 2026-10-31. It leaves out 2026-08-07 through 2026-08-13, when the five-minute contract used the 30-second stream. The Gamma sentence for that week compares the TWAP of the range with the start price. The checked 15-minute windows in that week use the 60-second stream. It does not use 2026-04-09 through 2026-05-19. The `pre-average` preset starts at the five-minute launch, so it mixes P3, the unused gap, and the pre-TWAP window.

## Study panel

Built on 2026-12-08 by `btcupdown study panel`. One row is one UTC clock cycle. The files are `data/processed/study/cycles_5m.parquet` and `cycles_15m.parquet`. They are derived from the 1-second bars. They are not a new download.

`signed_flow` is taker-buy quote minus taker-sell quote in each 10-second bin. A missing second is zero. `bin_close` is the forward-filled Binance 1-second close at the end of the bin. `twap_px` is the mean of those filled closes over the window. It is a Binance stand-in for the Chainlink average. The contract still settles on Chainlink.

The 5-minute catalog joins on `event_start_unix`. On 2026-12-08 that join covers the live 5-minute sample. The stored 15-minute catalog is 96 markets on 2026-12-06 and 2026-12-07, which is after the last Binance day (2026-12-05), so the 15-minute study rows are clock cycles and not confirmed listings.

2025-10-10 is not in the panel. The paper drops that day from intra-cycle figures.

On 2026-12-10, `demo/replicate_findings.ipynb` reads `cycles_5m.parquet` only. The locked report figures are computed from that panel. They are not computed from the 1-second bars, the Polymarket tape, Kalshi, or the live book.

## Join keys

- Polymarket `event_end_unix` is the expiry second. Binance `second_unix` aligns to that UTC second.
- Kalshi `close_time_unix` is the expiry second for `KXBTC15M`.
- Do not parse the Polymarket title to get the expiry. The title is Eastern Time.
