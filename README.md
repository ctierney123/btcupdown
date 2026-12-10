# BTC up/down settlement footprint data

Collectors for the CS 541 project "Early Detection of Settlement Manipulation Footprints in BTC Prediction Markets."

The study question, set on 2026-12-08, is in `agents/methodologies.md`. Flag suspicious cycles before the settlement push finishes. Test occurrence, direction, and lead time separately for each settlement close.

The commands download public market data and write parquet files. They do not place orders.

## Install

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install -e .
```

## Collect a small sample

```powershell
.\.venv\Scripts\python -m btcupdown collect --source binance --start 2026-12-05 --end 2026-12-05
.\.venv\Scripts\python -m btcupdown collect --source polymarket --horizon 5m --start 2026-12-06 --end 2026-12-06 --max-markets 2
.\.venv\Scripts\python -m btcupdown collect --source kalshi --start 2026-12-06 --end 2026-12-06 --max-markets 2
.\.venv\Scripts\python -m btcupdown live-binance --seconds 30
```

`--max-markets 0` means no cap. Dates are UTC and inclusive.

Paper windows are presets: `p1`, `p2`, `p3`, `pre-average`, `post-average`. See `agents/data-sources.md`.

```powershell
.\.venv\Scripts\python -m btcupdown collect --source binance --preset p3
```

`--include-makers` adds resting Polymarket wallets. The default tape is the taker side.

`--delete-zip` removes a Binance daily zip after the 1-second bars are written.

## Where files go

- `data/processed/binance/btcusdt_1s/date=YYYY-MM-DD/bars.parquet`
- `data/processed/polymarket/markets/horizon=5m/markets.parquet`
- `data/processed/polymarket/trades/horizon=5m/date=YYYY-MM-DD/{slug}.parquet`
- `data/processed/kalshi/markets/markets.parquet`
- `data/processed/kalshi/candles/date=YYYY-MM-DD/{ticker}.parquet`
- `data/processed/binance/live/session-{unix}/`

`data/` is gitignored. A full Binance backfill keeps about 70 MB of zip per day unless `--delete-zip` is set.

## Study

The study folds the 1-second bars one day at a time, then scores early detection on the compact cycle panel. It does not place orders. `data/` stays local.

```powershell
.\.venv\Scripts\python -m btcupdown study all
```

Stages are `panel`, `describe`, `dev`, `lock`, and `report`. The write-up is `reports/manipulation_findings.html`.

## Tests

```powershell
.\.venv\Scripts\python -m unittest discover -s tests
```

## Notes for the next session

Read `agents/README.md` before changing a collector. Endpoint quirks live in `agents/bugs.md`.
