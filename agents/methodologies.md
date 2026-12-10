# Methodologies

Record a new section when a second approach is tried for the same goal. State the goal, the choice, the reason, and the date.

## Goal: test whether a push can be flagged before it finishes

Choice on 2026-12-08: the study measures one hypothesis on the stored history. The model flags suspicious cycles. The success criterion is the time-split result inside each settlement period in the next section. One pooled score across periods is not a result.

Hypothesis: data available before the settlement push finishes can say three things. A cycle will be manipulated. The spot price will swing up or down during that push. The call beats a baseline at a stated lead time.

A manipulated cycle uses the label below. PushIntensity is at or above 16.11. The rule uses signed Binance dollar flow in the final 10 seconds, bin 29. The label exists only after bin 29 ends.

Direction is the sign of that period's close, end reference minus start reference. In the point-close period the price path is the 1-second bar close across bin 29. The sign of signed dollar flow in bin 29 is a check that the flow and the swing agree. The other periods use the close defined in the next section.

A cutoff is a time before the close reference finishes. Features stop at the cutoff. The scored cutoffs are 60, 30, and 10 seconds before expiry. In the point-close period, a cutoff at 10 seconds is the start of bin 29, and features at that cutoff exclude bin 29. In the minute-close period, those same seconds sit inside the minute that settles the contract.

The gauge uses one time split inside the period. Train on earlier cycles. Test on later cycles. Score every test cycle in that period. Occurrence uses precision, recall, and F1 against the base rate of that period's label. Direction uses accuracy against 50 percent on two sets: cycles the model flags, and cycles that meet the label. The earliest cutoff that beats both baselines is the lead time for that period.

Polymarket 15-minute scores stay inside the same close rule. They are the control for that rule. The paper reports a weak footprint there. Kalshi stays out of this test, per the scope choice on 2026-12-06.

The ranked scores are the suspicious-window list. The 2026-11-05 proposal also names push size and a human label loop. Those are not the success criterion for this test.

## Goal: keep each settlement close as its own detection problem

Choice on 2026-12-08: this split is required. Solve the early-detection test once for each close rule below. Keep the 5-minute contracts and the 15-minute contracts apart inside a rule.

Reason: the contract pays on a different price in each period. A last-second print can settle the point-price contract. That same print is a small part of a whole-window average. It is one second of the minute that settles the later contract. The goal is how soon a push shows before that close finishes. The sample, the label, the direction, and the cutoff follow the close. A model fit on one close and scored on another mixes those questions.

Window start is UTC. The Gamma sentences are in `agents/data-sources.md`.

1. Point close. 5-minute windows that start through 2026-08-06 23:55. 15-minute windows that start through 2026-08-06 23:45. The close is the Chainlink price at the end versus the price at the start. The swing finishes at the expiry second. The paper label, PushIntensity at or above 16.11 on bin 29, belongs to this close.

2. Whole-window average, 30-second feed. 5-minute windows that start from 2026-08-07 00:00 through 2026-08-13 23:55. The close compares the average over the whole 5 minutes with the start price. The feed is the 30-second stream. Keep this period alone.

3. Whole-window average, 60-second feed. 5-minute windows that start from 2026-08-14 00:00 through 2026-12-04 16:30. 15-minute windows that start from 2026-08-07 00:00 through 2026-12-04 16:30. The close compares the average over the whole title with the start price. Solve 5-minute and 15-minute separately. The average covers 300 seconds or 900 seconds.

4. Minute close. 5-minute windows that start at 2026-12-04 16:35 and later. 15-minute windows that start at 2026-12-04 16:45 and later. The close compares the 60-second average that ends at expiry with the 60-second average that ends at the open. The swing finishes at the end of that closing minute. A feature taken from inside that minute is part of the close.

The average periods need an occurrence label built from the flow that enters their close. Copying 16.11 from bin 29 onto those periods is rejected. The functions are `window_pressure`, `minute_pressure`, and `future_pressure` in `src/btcupdown/study/intensity.py`.

The stored price is the Binance 1-second close. The contract uses Chainlink. Name the Binance path as a stand-in. The files do not store the Chainlink open or close.

## Goal: obtain BTC spot order flow near each expiry

Choice on 2026-12-06: download the public Binance `aggTrades` daily zip and reduce it to 1-second signed bars.

Reason: the zip is complete, free, and already settled. One-second bars can answer a 60-second, 30-second, and 10-second cutoff. A full day stays in one small parquet file.

Rejected:

- Keep every raw aggregate trade. A day is about 70 MB compressed and much larger on disk after unpacking. The early-detection question does not need that grain in the first store.
- Use the raw `trades` zip instead of `aggTrades`. The raw file is larger (about 106 MB on 2026-12-05). Aggregate quantity still measures signed flow.
- Buy a tick archive from a vendor. Not required for the order-flow bars.

Not tried, and not rejected: rebuild sub-second bars for the last 10 seconds only, if 1-second bars hide the spike. The zip is still the input.

## Goal: obtain historical Binance order-book depth

Choice on 2026-12-06: do not backfill depth. Record best bid and ask going forward with `live-binance` on `data-stream.binance.vision`.

Reason: `data.binance.vision` has no `bookTicker` daily file for `BTCUSDT` (HTTP 404 on 2026-12-05). The paper's 100-millisecond five-level book is not in the public archive.

Rejected:

- Pay Tardis or another L2 vendor for the backfill. Out of scope until a model needs historical depth.
- Reconstruct depth from aggregate trades. Trades do not reveal resting size.

## Goal: obtain Polymarket fills with wallet ids

Choice on 2026-12-06: Gamma `/events/keyset` for the market list, then Data API v2 `/trades` for fills.

Reason: both endpoints are public. The trade row includes `proxy_wallet`. A direct slug walk is unnecessary because the keyset lists the markets.

Rejected:

- Page `GET /events` with a large `offset`. The API rejects deep offsets.
- Page keyset with `cursor`. That parameter is ignored and repeats the first page.
- Scrape Polygon logs first. The Data API already returns the wallet, side, price, size, and transaction hash. A chain backfill is a fallback if the API rate limit blocks a full history.
- Buy PMData or Marketlens history. Those products add historical L2 books. The official trade API is enough for the wallet tape.

Default trade mode is taker only. `--include-makers` is the wallet-graph mode. It costs a second pass because the API does not label maker rows.

Not tried: Goldsky or a subgraph bulk export. Use that if a full taker backfill is too slow through `/v2/trades`.

## Goal: obtain historical Polymarket order books

Choice on 2026-12-06: do not backfill books.

Reason: the official API serves the current book, not the book of a resolved 5-minute market. The paper's book feed covered about the last seven weeks of their sample and was collected live.

Rejected: paid book archives, until a model feature needs historical depth.

## Goal: obtain Kalshi 15-minute prices and outcomes

Choice on 2026-12-06: public Trade API v2, live markets after `market_settled_ts`, historical markets before it, 1-minute candles from the matching tier.

Reason: the calls need no API key. Settlement price, result, strike, and the intra-window path are all on those routes.

Rejected:

- Look for a Kalshi 5-minute BTC series. `KXBTC5M` is not a series. The 5-minute contract in this project is Polymarket only.
- Request 15-minute candles. `period_interval` does not accept 15. Fifteen 1-minute candles cover the window.

The study rebuild below does not read these files. The collector stays in the repo.

## Goal: scope the study sample

Choice on 2026-12-06: Binance spot and Polymarket 5-minute and 15-minute markets only. Omit Kalshi.

Reason: Dai, Jia, and Yu section 6.2 uses Polymarket fills and Binance spot trades. Their 15-minute comparison is the Polymarket 15-minute contract. Kalshi is not an input to that analysis.

## Goal: rebuild the paper's cycle panel

Choice on 2026-12-06: build the panel from `data/processed/binance/btcusdt_1s` and `data/processed/polymarket`. Those files are inputs. They are not the paper's tables.

The paper clock is a rolling 5-minute cycle, including dates with no Polymarket market. Each cycle has 30 bins of 10 seconds, indexed 0 through 29. Bin 29 is the final 10 seconds. The body is bins 0 through 24. Sum the 1-second bars into a bin. A missing second has zero flow.

Binance order flow in a bin is taker-buy quote minus taker-sell quote, the sum of `buy_quote_qty - sell_quote_qty`. The paper writes the same quantity as signed taker dollar volume. Absolute order flow is the absolute value. `aggTrades` merges prints that share a price and a millisecond and keeps the merged quantity, so the dollar sum matches the raw prints.

PushIntensity for a cycle is absolute flow in bin 29 divided by the median absolute flow across body bins 0 through 24. In the paper's P3 sample, a manipulated cycle has PushIntensity at or above 16.11, the 90th percentile of that sample. A pass on 2026-12-08 over the stored bars, with 2025-10-10 left out, rebuilt P3 as 16,128 cycles. The 90th percentile on that panel is 16.11. The median cycle gross quote volume is $3.15 million. Mean absolute flow in bin 29 is 2.50 times the mean body bin. The same ratio is 0.90 on the stored part of P1.

Polymarket signed flow uses the taker tape. An aggressive Up buy or a Down sell is bullish Up. Share flow is signed `size`. Dollar flow is signed `price * size`. The taker row is the paper's single aggressor record. `--include-makers` is the wallet-position pass. Do not add maker rows into the volume sums.

A cycle is near the money when the last taker Up price with time-to-expiry in [10, 12] seconds is within 0.10 of 0.50. The stored trade timestamp is a whole second, so a fill on the edge of that window can fall in the wrong bin.

Not rebuildable from the public archive, checked on 2026-12-06:

- Binance absolute return and depth. The paper uses the 100-millisecond five-level book mid and the resting size within 0.10 of the mid. Trade `close` is a price substitute. It is not the mid.
- Polymarket depth and midquote. The paper's book feed covers about the last seven weeks and was collected live. Last trade price can stand in for the contract price.
- The Chainlink strike and settlement print. The market row stores the venue winner and `resolution_source`. It does not store the oracle open or close.

Paper windows from the 2026-11-23 version: P1 is 2025-07-01 through 2025-10-08, P2 is 2025-10-09 through 2026-02-11, and P3 is 2026-02-12 through 2026-04-08. The pre-TWAP window is 2026-05-20 through 2026-08-06. The TWAP window is 2026-08-14 through 2026-10-31. Leave out 2026-08-07 through 2026-08-13. The paper does not use 2026-04-09 through 2026-05-19. Drop 2025-10-10 from the intra-cycle Binance figures. The five-minute contract is dormant until 2026-02-12 even when the API lists earlier rows. Late February 2026 and March 2026 contain cycles with no Polymarket trades. The paper drops those cycles from Polymarket analyses and keeps them in the Binance panels.

## Goal: label a manipulated contract

Choice on 2026-12-08: keep the paper's rule for the legacy push in every period. A legacy push has PushIntensity at or above 16.11. The stored P3 panel reproduces that cut (16.11 on 16,128 cycles). The cut is not refit on later windows.

Reason: the cut matched the paper on the rebuild. Later windows can then be compared with it. A 10% rate inside P3 is the definition of the cut. It is not a finding.

The average-price prediction label is separate. Window pressure is absolute net signed flow over all bins divided by the median absolute bin. The cut is the 90th percentile of the training cycles only. The residual label uses the same form, but the numerator is only the bins still unfinished at the cutoff. Finished flow is not in that numerator. The minute-close descriptive score is minute pressure: absolute net flow in the last 60 seconds divided by the median absolute bin before that minute.

The legacy push remains the comparable occurrence target across rules. Window pressure is a nowcast of flow that includes seconds already printed. Residual pressure is the early-detection target for flow that has not printed yet.

## Goal: choose an early-detection model without touching the later window

Choice on 2026-12-08: a horse race on the development window. Validation average precision picks the model and the feature set at each cutoff. The F1 threshold is picked on that same validation slice. The later window is scored once, after the choice.

Development for point close is the live point-close cycles before 2026-07-01, excluding 2026-04-09 through 2026-05-19. The later window is 2026-07-01 through the end of point close. Development for the 60-second average is 2026-08-14 through 2026-10-31. The later window is 2026-11-01 until the minute-close rule. The 30-second week is split 60/20/20 inside the week. The minute-close sample is not used to fit.

Feature sets: context (hour, weekday, previous-cycle push, trailing rates), inside (finished bins only), and both. Algorithms: last-bin ratio rule, L2 logistic regression, histogram gradient boosting, and a shallow random forest. Early stopping inside the booster is off, because its default validation split is random in time.

A cutoff beats the base rate only when the bootstrap 2.5th percentile of test average precision is above the test base rate. Official cutoffs are 60, 30, and 10 seconds. 120 seconds is exploratory.

Rejected: random k-fold, a threshold or a scaler fit on the test window, features from a bin that is still open, and copying 16.11 onto window pressure or residual pressure.

Result on 2026-12-08, from `reports/locked_metrics.json`. Five-minute point close, later window 2026-07-01 through 2026-08-06, 10,656 cycles, legacy-push rate 11.4%. The validation winner is histogram gradient boosting on context plus the finished path. At 60 seconds, average precision is 0.303 (interval 0.278 to 0.330) against a base rate of 0.114. At 10 seconds it is 0.388. Precision at the validation threshold is 30.5% at 60 seconds, with recall 47.2%. The 120-second exploratory cutoff also clears the base rate.

On the later 60-second-average window the legacy-push rate is 2.8%. Logistic regression average precision is about 0.10, and the interval still clears 0.028. Precision is about 13%.

Direction of the last ten seconds is about 52% until 10 seconds. At 10 seconds on the point-close later window, accuracy is 57.8%. A momentum rule that continues the finished path is at or below 50%.

Window-pressure scores are higher because the label includes flow already printed. Residual unseen-flow average precision on the point-close later window is 0.37 to 0.42. The minute-close transfer is not a usable detector: 377 five-minute cycles and a 0.8% legacy-push rate.

## Goal: reproduce the locked findings in one Colab notebook

Choice on 2026-12-10: `demo/replicate_findings.ipynb` loads `data/processed/study/cycles_5m.parquet` and refits the known winners. Point close refits histogram gradient boosting on context plus the finished path, plus the last-bin ratio rule, at 60, 30, and 10 seconds. The later 60-second-average window refits logistic regression at 60 seconds. The minute-close rows receive the frozen point-close model. The notebook does not rerun the development horse race.

Reason: the horse race on 2026-12-08 already chose those recipes. A second fit on the same split reproduces `reports/locked_metrics.json`. The notebook needs scikit-learn 1.9.1 and NumPy 2.5.5. Collectors, Kalshi, depth, and `reports/dev_metrics.json` stay out.
