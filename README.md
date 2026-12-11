# BTC up/down settlement footprint

Collectors and the early-detection study for the CS 541 project "Predicting Manipulation in Bitcoin Up/Down Contracts on Pediction Markets"

The study asks whether public data can flag a suspicious cycle before the settlement push finishes. Occurrence, direction, and lead time are scored separately for each settlement close. The commands download public market data and fit models on stored history. 

The write-up is `reports/manipulation_findings.html`. The numbers behind it are `reports/descriptive.json`, `reports/dev_metrics.json`, and `reports/locked_metrics.json`. The five-minute checks that refit the locked winners are in `demo/replicate_findings.ipynb`.

Run every command from this directory.

## Install

Python 3.11 or newer. The locked fits were produced with NumPy 2.5.5 and scikit-learn 1.9.1. Install those pins last so a wider pin in `requirements.txt` does not replace them.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -U pip
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m pip install "numpy==2.5.5" "scikit-learn==1.9.1" "matplotlib>=3.8" "nbconvert>=7" "ipykernel>=6"
.\.venv\Scripts\python -m ipykernel install --sys-prefix --name python3
.\.venv\Scripts\python -c "import numpy, sklearn; print(numpy.__version__, sklearn.__version__)"
```

The last line prints `2.5.5 1.9.1`.

## Reproduce the five-minute locked scores

This path uses the cycle panel already in the repo: `data/processed/study/cycles_5m.parquet` (128,736 five-minute cycles, about 95 MB). It refits the known winners. It does not rerun the model training, and it does not read the 1-second bars, the Polymarket tape, Kalshi, or the live book.

```powershell
.\.venv\Scripts\python -m nbconvert --execute --to html --ExecutePreprocessor.timeout=3600 demo/replicate_findings.ipynb --output-dir reports
```

A finished run writes `reports/replicate_findings.html`. The notebook stops on the first failed check. These lines are the pass:

- Point-close development is 28,224 cycles. The later window is 10,656 cycles with a legacy-push rate of 11.4%.
- Histogram gradient boosting on context plus the finished path, later window: average precision 0.303 at 60 seconds (interval 0.278 to 0.330), 0.321 at 30 seconds, and 0.388 at 10 seconds. Precision and recall at 60 seconds are 30.5% and 47.2%.
- The later 60-second-average window is 9,703 cycles with a legacy-push rate of 2.8%. Logistic regression at 60 seconds has average precision 0.101 and precision 12.9%.
- The minute-close transfer is 377 cycles with a legacy-push rate of 0.8%. That score does not clear the base rate at 60 seconds.

The same notebook can be opened and run from top to bottom with this virtual environment as the kernel. Restart the kernel after the install cell if NumPy or scikit-learn was already imported.

## Rebuild the full report from Binance

This path rewrites both cycle panels, the descriptive tables, the horse race, the locked scores, and `reports/manipulation_findings.html`.

The stored sample is every UTC day from 2025-09-14 through 2026-12-05. That span is 448 days and has no gap. Keep 2025-10-10 in the download. The fold uses that day's last price, then drops the day from the panel, matching the paper. One daily zip is about 70 MB. The full span is about 31 GB of zip files. `--delete-zip` removes each zip after that day's bars are written. A day that already has `bars.parquet` is skipped. A missing archive returns HTTP 404, counts as a failure, and still lets the other days finish. The command then exits 1. Run the same command again after Binance publishes the file.

```powershell
.\.venv\Scripts\python -m btcupdown collect --source binance --start 2025-09-14 --end 2026-12-05 --delete-zip
```

The committed `cycles_5m.parquet` makes `study panel` skip the fold. Pass `--rebuild` so both panels are written again. The P3 probe runs first. It reads 2026-02-12 through 2026-04-08 and exits if that span is not 16,128 cycles.

```powershell
.\.venv\Scripts\python -m btcupdown study panel --rebuild
```

The probe line for this sample is:

```text
P3 probe cycles=16128 p90=16.1085 median_gross=3154476 end_to_body=2.497
```

The fold then prints `panel 5m rows=128736` and `panel 15m rows=42912`.

### Live-listing counts

Model scores read the cycle panels. The descriptive page also joins the Polymarket market catalog. Trade files are unused by `study`. `--max-markets 1` still writes the full catalog for the date window, then downloads fills for one market.

The published five-minute catalog runs from 2025-12-18 through 2026-12-07. Joined to the panel above, that file marks 96,935 catalog cycles and 85,491 live cycles. The published fifteen-minute catalog does not overlap those Binance days, so the fifteen-minute live count in `reports/descriptive.json` is 0. Leave the fifteen-minute catalog uncollected when the goal is to match that file.

```powershell
.\.venv\Scripts\python -m btcupdown collect --source polymarket --horizon 5m --start 2025-12-18 --end 2026-12-07 --max-markets 1
```

### Score and write the page

`study dev` is the horse race. It fits the rule, logistic regression, histogram gradient boosting, and a random forest at 120, 60, 30, and 10 seconds for each task in `src/btcupdown/study/runner.py`. It does not score the later window. `study lock` refits each validation winner once on that later window. `study report` reads the three JSON files and writes the HTML page.

```powershell
.\.venv\Scripts\python -m btcupdown study describe
.\.venv\Scripts\python -m btcupdown study dev
.\.venv\Scripts\python -m btcupdown study lock
.\.venv\Scripts\python -m btcupdown study report
```

`study all --rebuild` runs the probe, the fold, and those four stages in that order. Use it after the Binance days are on disk.

`describe` exits unless P3 has 16,128 cycles and a push-intensity 90th percentile between 10 and 25. The line for this sample is:

```text
P3 p90=16.1085 end_to_body=2.497
```

`report` prints `wrote` and the path to `reports/manipulation_findings.html`.

Omit `--only` on a full run. `--only` writes a partial `reports/dev_metrics.json` unless `--append` is also set. `--skip-probe` skips the P3 check. Leave it off for a reproduction.

## Tests

```powershell
.\.venv\Scripts\python -m unittest discover -s tests
```

## Other collects

These commands are not inputs to the report above.

```powershell
.\.venv\Scripts\python -m btcupdown collect --source binance --start 2026-12-05 --end 2026-12-05
.\.venv\Scripts\python -m btcupdown collect --source polymarket --horizon 5m --start 2026-12-06 --end 2026-12-06 --max-markets 2
.\.venv\Scripts\python -m btcupdown collect --source kalshi --start 2026-12-06 --end 2026-12-06 --max-markets 2
.\.venv\Scripts\python -m btcupdown live-binance --seconds 30
```

`--max-markets 0` means no cap on Polymarket trade files and Kalshi candle files. Dates are UTC and inclusive.

Paper windows are presets: `p1`, `p2`, `p3`, `pre-average`, `post-average`. The date bounds are in `agents/data-sources.md`.

```powershell
.\.venv\Scripts\python -m btcupdown collect --source binance --preset p3
```

`--include-makers` adds resting Polymarket wallets. The default tape is the taker side.

## Where files go

- `data/processed/binance/btcusdt_1s/date=YYYY-MM-DD/bars.parquet`
- `data/processed/polymarket/markets/horizon=5m/markets.parquet`
- `data/processed/polymarket/trades/horizon=5m/date=YYYY-MM-DD/{slug}.parquet`
- `data/processed/kalshi/markets/markets.parquet`
- `data/processed/kalshi/candles/date=YYYY-MM-DD/{ticker}.parquet`
- `data/processed/binance/live/session-{unix}/`
- `data/processed/study/cycles_5m.parquet`
- `data/processed/study/cycles_15m.parquet`
- `reports/descriptive.json`
- `reports/dev_metrics.json`
- `reports/locked_metrics.json`
- `reports/manipulation_findings.html`

`data/` is gitignored except `data/processed/study/cycles_5m.parquet`. A full Binance backfill keeps about 70 MB of zip per day unless `--delete-zip` is set.

