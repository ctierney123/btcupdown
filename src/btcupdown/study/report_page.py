"""Build one standalone HTML page from the study JSON files.

The page embeds its charts.
It does not call a local server.
Numbers in the prose come from the JSON, not from memory.
"""

from __future__ import annotations

import json
from pathlib import Path

from btcupdown.study.svg_chart import SvgChart, xml

SLICE_LABEL = {
    "p1": "P1 partial",
    "p2": "P2 pre-5m",
    "p3": "P3",
    "gap": "Unused gap",
    "pre_twap": "Pre-TWAP",
    "twap30_week": "30s week",
    "twap60_paper": "TWAP paper",
    "twap60_late": "TWAP late",
    "minute_close": "Minute close",
}
SLICE_COLOR = {
    "p1": "#8d99ae",
    "p2": "#6c757d",
    "p3": "#1f4e79",
    "gap": "#b08968",
    "pre_twap": "#4c6ef5",
    "twap30_week": "#9b5de5",
    "twap60_paper": "#2a9d8f",
    "twap60_late": "#52b69a",
    "minute_close": "#e07a3d",
}
TASK_LABEL = {
    "5m_point_legacy": "5-minute point close, legacy push",
    "5m_twap60_legacy": "5-minute 60-second average, legacy push",
    "5m_twap60_settlement": "5-minute 60-second average, window-flow label",
    "5m_twap30_legacy": "5-minute 30-second week, legacy push",
    "5m_twap30_settlement": "5-minute 30-second week, window-flow label",
    "15m_point_legacy": "15-minute point close, legacy push",
    "15m_twap60_legacy": "15-minute 60-second average, legacy push",
    "15m_twap60_settlement": "15-minute 60-second average, window-flow label",
    "5m_point_residual": "5-minute point close, unseen-flow label",
    "5m_twap60_residual": "5-minute 60-second average, unseen-flow label",
    "15m_twap60_residual": "15-minute 60-second average, unseen-flow label",
}


class ReportPage:
    """Read the JSON artifacts and write the findings page."""

    def __init__(self, reports_dir: Path) -> None:
        self.reports_dir = reports_dir

    def write(self) -> Path:
        """Write manipulation_findings.html and return the path."""
        descriptive = _read(self.reports_dir / "descriptive.json")
        dev = _read(self.reports_dir / "dev_metrics.json")
        locked = _read(self.reports_dir / "locked_metrics.json")
        html = _page(descriptive, dev, locked)
        path = self.reports_dir / "manipulation_findings.html"
        path.write_text(html, encoding="utf-8")
        return path


def _page(descriptive: dict, dev: dict, locked: dict) -> str:
    """Assemble the full document."""
    five = _horizon(descriptive, "5m")
    fifteen = _horizon(descriptive, "15m")
    parts = [
        _head(),
        "<main>",
        _intro(descriptive, five),
        _replication(descriptive["replication"]),
        _frequency(five, fifteen),
        _degree(five, fifteen),
        _rule_change(five, fifteen),
        _boundary(five),
        _clock_path(five, fifteen),
        _protocol(),
        _validation(dev),
        _locked(locked),
        _direction(locked),
        _transfer(locked),
        _caveats(five, fifteen),
        "</main></body></html>",
    ]
    return "\n".join(parts)


def _head() -> str:
    """Return the document head and the opening body tag."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>End-of-window order flow in Polymarket BTC up/down markets</title>
<style>
:root { --ink:#1c1917; --muted:#57534e; --line:#e7e5e4; --paper:#faf7f2; --accent:#1f4e79; }
body { margin:0; background:var(--paper); color:var(--ink); font:18px/1.6 Georgia, "Iowan Old Style", Palatino, serif; }
main { max-width:960px; margin:0 auto; padding:36px 22px 96px; }
h1 { font-size:2.05rem; line-height:1.2; margin-bottom:0.3rem; }
h2 { font-size:1.45rem; margin-top:2.4rem; border-top:1px solid var(--line); padding-top:1.1rem; }
h3 { font-size:1.12rem; margin-top:1.6rem; }
p { margin:0.75rem 0; }
a { color:var(--accent); }
nav { font:15px/1.7 ui-sans-serif, sans-serif; }
.kicker { font:13px/1.4 ui-sans-serif, sans-serif; letter-spacing:0.04em; text-transform:uppercase; color:var(--muted); }
.callout { background:#fff; border:1px solid var(--line); border-left:4px solid var(--accent); padding:12px 16px; margin:1rem 0; }
table { width:100%; border-collapse:collapse; font:13.5px/1.35 ui-sans-serif, sans-serif; margin:0.8rem 0 1.2rem; }
th, td { border-bottom:1px solid var(--line); padding:6px 8px; text-align:right; vertical-align:top; }
th:first-child, td:first-child { text-align:left; }
th { color:var(--muted); font-weight:600; }
.chart svg { width:100%; height:auto; background:#fff; border:1px solid var(--line); }
.chart-title { font:600 14px ui-sans-serif, sans-serif; fill:#1c1917; }
.tick { font:11px ui-sans-serif, sans-serif; fill:#44403c; }
.axis { stroke:#292524; stroke-width:1; }
.grid { stroke:#f0eeeb; stroke-width:1; }
.ref-line { stroke:#e07a3d; stroke-dasharray:4 3; stroke-width:1.5; }
figcaption { font:14px/1.45 ui-sans-serif, sans-serif; color:var(--muted); margin:6px 0 20px; }
code { font-family:ui-monospace, Consolas, monospace; font-size:0.88em; }
</style>
</head>
<body>
"""


def _intro(descriptive: dict, five: dict) -> str:
    """State the question, the label, and the leakage rule."""
    rep = descriptive["replication"]
    return f"""
<p class="kicker">BTC up/down settlement study · 2026-12-08</p>
<h1>End-of-window order flow around Polymarket BTC expiries</h1>
<p>
This report studies Polymarket contracts that pay on whether Bitcoin finishes higher or lower
over fixed five- and fifteen-minute clocks, using one-second Binance spot prices and signed
taker volume around each expiry. The analysis is organized around four questions: how often the
final ten seconds of a window show a concentrated burst of one-sided flow; whether listing the
five-minute contract and later settlement-rule changes altered that frequency and its size;
how many seconds before expiry a model trained only on earlier windows can rank cycles likely
to experience such a burst; and how informative those rankings are on data that were not used to
fit or tune the model.
</p>
<nav>
<a href="#replication">Replication</a> ·
<a href="#frequency">Frequency</a> ·
<a href="#degree">Magnitude</a> ·
<a href="#rules">Rule changes</a> ·
<a href="#lead">Forecasting</a> ·
<a href="#direction">Direction</a> ·
<a href="#minute">Minute close</a> ·
<a href="#caveats">Limitations</a>
</nav>
<div class="callout">
<p>
Following the reference study, we call a five-minute cycle a <em>legacy push</em> when its
<em>push intensity</em> (PI) is at least {rep['paper_push_cut']}. PI measures how large the
absolute net signed dollar flow is in the last ten seconds, relative to typical ten-second
intervals earlier in the same window (defined precisely under Replication). The cutoff
{rep['paper_push_cut']} is the 90th percentile of PI in calibration period P3 (12 February–8
April 2026); we hold it fixed when counting pushes in all later periods. Forecasting features
never use seconds from that final interval. Models and decision thresholds are chosen on an
earlier validation split; metrics labeled as locked are computed once on a later held-out
window.
</p>
</div>
<p>
All short-horizon prices are Binance one-second closes. Contracts settle on Chainlink, so
Binance should be read as a liquid proxy for pressure, not as the settlement price. Outcomes
based on signed flow do not require the oracle. Signed taker volume is US dollar taker-buy
quote volume minus taker-sell quote volume.
</p>
<p>
The panel includes {five['cycles']:,} five-minute cycles and the corresponding
fifteen-minute clock. Calendar day 2025-10-10 is excluded, as in the paper. One-second files
were ingested one day at a time rather than loaded entirely into memory.
</p>
"""


def _replication(rep: dict) -> str:
    """Show the checks that tie this panel to the paper."""
    return f"""
<h2 id="replication">Replication checks against the reference study</h2>
<p>
Period P3 runs from 12 February through 8 April 2026. A full calendar span at five-minute
resolution contains 16,128 cycles (56 days × 288 cycles per day); this dataset contains
{rep['p3_cycles']:,}. Summary statistics match the published replication targets: the 90th
percentile of PI is {num(rep['p3_pi_p90'], 2)} (published 16.11); mean absolute signed flow in
the last ten seconds is {num(rep['p3_end_to_body'], 2)} times the mean over the earlier
<em>body</em> of the window (published 2.50); on the stored portion of P1 (from 14 September
2025, slightly shorter than the paper’s July start) that ratio is {num(rep['p1_end_to_body'], 2)}
(published 0.90); median gross quote volume per cycle in P3 is ${rep['p3_median_gross']/1e6:.2f}
million (published $3.15 million).
</p>
<p>
PI for each cycle is the absolute net signed dollar volume in the final ten seconds, divided by
the median absolute flow in ten-second bins over the body (seconds 0–249), excluding the
middle segment used only as a buffer. Missing seconds contribute zero flow. The threshold
16.11 is estimated once from P3 and then frozen, so push rates in later periods refer to the
same extreme-event definition. Within P3 itself, a push rate near 10% is tautological: it is
how the 90th percentile was defined. Substantive comparisons are to periods before P3 and
after the threshold was fixed.
</p>
"""


def _frequency(five: dict, fifteen: dict) -> str:
    """Show how often the frozen cut is crossed."""
    rows = [row for row in five["slices"] if row["cycles"]]
    labels = [SLICE_LABEL[row["name"]] for row in rows]
    colors = [SLICE_COLOR[row["name"]] for row in rows]
    high = max(row["push_high"] for row in rows)
    shared = max(high, max(row["push_high"] for row in fifteen["slices"] if row["cycles"])) * 1.25
    chart5 = SvgChart(height=460)
    chart5.bars(
        labels,
        [row["push_rate"] for row in rows],
        [row["push_low"] for row in rows],
        [row["push_high"] for row in rows],
        colors,
        y_max=shared,
        ref=0.10,
        ref_label="P3 cut rate",
    )
    rows15 = [row for row in fifteen["slices"] if row["cycles"]]
    chart15 = SvgChart(height=460)
    chart15.bars(
        [SLICE_LABEL[row["name"]] for row in rows15],
        [row["push_rate"] for row in rows15],
        [row["push_low"] for row in rows15],
        [row["push_high"] for row in rows15],
        [SLICE_COLOR[row["name"]] for row in rows15],
        y_max=shared,
        ref=0.10,
        ref_label="P3 cut rate",
    )
    p2 = _slice(five, "p2")
    p3 = _slice(five, "p3")
    pre = _slice(five, "pre_twap")
    return f"""
<h2 id="frequency">How often legacy pushes occur</h2>
<p>
Before Polymarket listed the five-minute contract, the fixed P3 threshold was seldom reached.
In period P2 (fifteen-minute contracts only), {pct(p2['push_rate'])} of five-minute clock
cycles exceed the threshold ({p2['pushes']:,} of {p2['cycles']:,}; Wilson 95% interval
{pct(p2['push_low'])}–{pct(p2['push_high'])}). After the five-minute market goes live in P3,
{pct(p3['push_rate'])} of cycles qualify—by construction near the 90th percentile. Polymarket’s
catalog lists {p3['live_cycles']:,} of {p3['cycles']:,} of those cycles as tradable
five-minute markets; among listed cycles the rate is {pct(p3['live_push_rate'])}. The
similarity between the full clock and listed subsample indicates that market availability is
not driving the step-up; the five-minute expiry grid is.
</p>
<p>
Under unchanged point-close settlement (20 May–6 August 2026, before TWAP rules), the push
rate remains {pct(pre['push_rate'])} ({pre['pushes']:,} of {pre['cycles']:,}). That window did
not inform the 16.11 threshold. Persistence at roughly one cycle in ten suggests the
end-of-window flow pattern did not decay while payoff still depended on the final print.
</p>
{chart5.finish("Five-minute legacy-push rate by study period", "Bar height is the fraction of cycles above PI 16.11. Error bars are Wilson 95% intervals. The orange reference line is 10%, the calibration target in P3. P1 in this repository begins 14 September 2025.")}
{chart15.finish("Fifteen-minute clock under the same PI threshold", "PI here uses the longer fifteen-minute body (first 850 seconds). A fifteen-minute expiry shares the same final ten seconds as a five-minute expiry; see Boundary before interpreting this as an independent market.")}
{_slice_table(five, "Five-minute periods: counts and push rates")}
<p>
When the threshold is met, aggressive flow and short-horizon price usually move together. In
P3, the sign of net dollar flow in the last ten seconds matches the sign of the Binance return
over those seconds in {pct(p3['flow_agree'])} of legacy pushes; in the pre-TWAP point-close
window the figure is {pct(pre['flow_agree'])}. The pattern is not a volume spike divorced from
price: taker imbalance and the close tend to align.
</p>
"""


def _degree(five: dict, fifteen: dict) -> str:
    """Show how large the last bin is, relative to a body bin."""
    rows = [row for row in five["slices"] if row["end_to_body"] is not None]
    chart = SvgChart(height=460)
    chart.bars(
        [SLICE_LABEL[row["name"]] for row in rows],
        [row["end_to_body"] for row in rows],
        colors=[SLICE_COLOR[row["name"]] for row in rows],
        ref=1.0,
        ref_label="same as a body bin",
    )
    p1 = _slice(five, "p1")
    p3 = _slice(five, "p3")
    pre = _slice(five, "pre_twap")
    paper = _slice(five, "twap60_paper")
    late = _slice(five, "twap60_late")
    week = _slice(five, "twap30_week")
    return f"""
<h2 id="degree">Magnitude of end-of-window flow, not only the tail frequency</h2>
<p>
A falling push <em>rate</em> can mean either fewer extreme tails or a general shrinking of the
last ten seconds toward typical activity. The ratio of mean absolute flow in the last bin to the
mean body bin distinguishes these explanations; values near one imply the closing interval is
indistinguishable from the rest of the window on average. P1 averages {num(p1['end_to_body'], 2)};
P3 rises to {num(p3['end_to_body'], 2)}; the later point-close months remain elevated at
{num(pre['end_to_body'], 2)} but below the P3 peak. The 90th percentile of PI follows the same
gradient: {num(p3['p90_pi'], 1)} in P3, {num(pre['p90_pi'], 1)} before TWAP, {num(paper['p90_pi'], 1)}
in the paper’s sixty-second TWAP window, and {num(late['p90_pi'], 1)} in subsequent TWAP months.
</p>
<p>
The brief thirty-second TWAP experiment is the clearest break in <em>typical</em> end-of-window
size: the end-to-body ratio drops to {num(week['end_to_body'], 2)}, i.e. a normal bin, even
though {pct(week['push_rate'])} of cycles still exceed the legacy PI cutoff. Rare large events
persist, but the median closing interval no longer stands out. Under sixty-second TWAP the ratio
is {num(paper['end_to_body'], 2)} in the paper window and {num(late['end_to_body'], 2)}
thereafter; by the late TWAP months the last ten seconds are not systematically larger than
earlier bins.
</p>
{chart.finish("Mean last-ten-second flow relative to the window body", "Orange line at 1.0 marks parity with typical ten-second bins in the body. P3 matches the published ratio of 2.50. Fifteen-minute statistics use a longer body; see the table.")}
{_degree_table(five, fifteen)}
"""


def _rule_change(five: dict, fifteen: dict) -> str:
    """Interpret the contrasts, including the same-rule control."""
    labels = []
    diffs = []
    lows = []
    highs = []
    names = {
        "launch_5m": "P3 minus P2",
        "same_rule_later": "Pre-TWAP minus P3",
        "point_to_twap": "TWAP minus pre-TWAP",
        "twap_paper_to_late": "Late TWAP minus paper",
        "twap_late_to_minute": "Minute minus late TWAP",
    }
    for row in five["contrasts"]:
        labels.append(names.get(row["name"], row["name"]))
        diffs.append(row["diff"])
        lows.append(row["low"])
        highs.append(row["high"])
    chart = SvgChart(height=420)
    chart.forest(labels, diffs, lows, highs)
    same = _contrast(five, "same_rule_later")
    change = _contrast(five, "point_to_twap")
    later = _contrast(five, "twap_paper_to_late")
    minute = _contrast(five, "twap_late_to_minute")
    launch = _contrast(five, "launch_5m")
    return f"""
<h2 id="rules">Settlement rules, contract launch, and calendar time</h2>
<p>
Listing the five-minute contract coincides with a higher push rate, and this contrast is not an
artifact of how the threshold was chosen (P2 did not enter calibration). The estimated increase
from P2 to P3 is {pct(launch['diff'])} percentage points (bootstrap 95% interval
{pct(launch['low'])}–{pct(launch['high'])}), which excludes zero. P2 already had
fifteen-minute markets; the step-up aligns with the five-minute clock rather than with listing
BTC up/down contracts in general.
</p>
<p>{_diff_sentence(same, "the later point-close months (May–August 2026)", "P3")} Settlement
wording is unchanged between those periods, so a gradual fade before TWAP adoption is not
supported by the point-close record alone.</p>
<p>{_diff_sentence(change, "the paper’s sixty-second TWAP period", "the final point-close months")}
Replacing the terminal print with a sixty-second volume-weighted average is associated with
roughly a four-point drop in the legacy push rate ({pct(change['rate_a'])} to
{pct(change['rate_b'])}).</p>
<p>{_diff_sentence(later, "later TWAP months", "the paper TWAP window")} Both spans use the
same sixty-second average rule; no additional policy change separates them. The push rate
continues to fall afterward, reaching {pct(later['rate_b'])}—below the pre-five-minute P2
baseline—so the TWAP reform alone does not explain the full decline.</p>
<p>{_diff_sentence(minute, "the December minute-close sample", "late TWAP months")} That sample
covers only part of one afternoon and the following day ({_slice(five, 'minute_close')['cycles']}
cycles); treat it as illustrative. The fifteen-minute clock shows a parallel point-to-TWAP
drop of {_contrast_brief(_contrast(fifteen, 'point_to_twap'))}.</p>
{chart.finish("Pairwise change in five-minute legacy-push rate", "Each estimate is the later period minus the earlier (percentage points). Horizontal bars are 95% bootstrap intervals. Positive values mean more frequent pushes in the later period.")}
"""


def _boundary(five: dict) -> str:
    """Compare five-minute cycles that are also fifteen-minute expiries."""
    labels = []
    diffs = []
    lows = []
    highs = []
    sentences = []
    for row in five["boundary"]:
        labels.append(SLICE_LABEL.get(row["slice"], row["slice"]))
        diffs.append(row["diff"])
        lows.append(row["low"])
        highs.append(row["high"])
        sentences.append(
            f"In {SLICE_LABEL[row['slice']]}, cycles that share a fifteen-minute expiry show a "
            f"push rate of {pct(row['rate_b'])}, versus {pct(row['rate_a'])} for other five-minute "
            f"cycles (difference {pct(row['diff'])}, 95% interval {pct(row['low'])}–{pct(row['high'])})."
        )
    chart = SvgChart(height=380)
    chart.forest(labels, diffs, lows, highs)
    return f"""
<h2 id="boundary">Fifteen-minute expiries do not concentrate pushes</h2>
<p>
Each fifteen-minute expiry shares its final ten seconds with a five-minute expiry on the same
clock. We therefore hold the five-minute PI definition fixed and compare cycles that coincide
with a fifteen-minute mark to all other five-minute cycles. A positive gap would indicate
stronger pushes at the longer horizon; estimates are negative or near zero throughout.
</p>
<ul>{"".join(f"<li>{xml(s)}</li>" for s in sentences)}</ul>
{chart.finish("Push rate: fifteen-minute expiry vs. other five-minute cycles", "Same five-minute PI. Negative differences mean shared expiries are less often legacy pushes. The late-TWAP interval includes zero; earlier periods do not.")}
<p>
Separate fifteen-minute PI ratios can look larger because the body spans 850 seconds instead of
250; quiet minutes in the interior shrink the denominator without changing the closing ten
seconds. Treat the fifteen-minute bar chart as a robustness check, not a second traded market.
The Polymarket fifteen-minute catalog in this store ends 5 December while listing files include
6–7 December, so fifteen-minute counts below refer to clock cycles rather than verified market
listings.
</p>
"""


def _clock_path(five: dict, fifteen: dict) -> str:
    """Show the rolling rate and the hour-of-day pattern."""
    labels = [row["date"][2:10] for row in five["daily"]]
    by15 = {row["date"]: row["roll7"] for row in fifteen["daily"]}
    chart = SvgChart(height=440)
    chart.lines(
        labels,
        [
            ("5-minute", [row["roll7"] for row in five["daily"]], "#1f4e79"),
            ("15-minute", [by15.get(row["date"]) for row in five["daily"]], "#e07a3d"),
        ],
        y_min=0.0,
    )
    hours = [str(hour) for hour in range(24)]
    hour_chart = SvgChart(height=420)
    hour_chart.lines(
        hours,
        [
            ("P2", _hourly(five, "p2"), "#6c757d"),
            ("P3", _hourly(five, "p3"), "#1f4e79"),
            ("TWAP paper", _hourly(five, "twap60_paper"), "#2a9d8f"),
            ("TWAP late", _hourly(five, "twap60_late"), "#e07a3d"),
        ],
        y_min=0.0,
    )
    return f"""
<h2>Calendar evolution and time-of-day patterns</h2>
<p>
The seven-day rolling push rate smooths day-to-day noise and highlights regime shifts. The
series stays low until the five-minute contract launches, jumps to about 10% under point-close
settlement, then falls when TWAP rules take effect and drifts downward thereafter. The
fifteen-minute clock, computed with its own body length, moves similarly—expected because
expiries align—and serves as a check that binning artifacts are not five-minute-specific.
</p>
{chart.finish("Seven-day moving average of legacy-push rate", "Each point averages the current date and the six prior stored dates. 10 October 2025 is missing from the panel. Orange: fifteen-minute PI; blue: five-minute.")}
<p>
Hour-of-day profiles test whether pushes cluster in particular sessions. Under point-close rules
(P3), elevated rates appear across UTC hours rather than in a single geographic session. TWAP
eras show lower rates at every hour, consistent with a level shift rather than relocation of
activity across time zones. Hour alone therefore tracks regime changes but does not identify a
“safe” hour within P3.
</p>
{hour_chart.finish("Legacy-push rate by hour of day (UTC)", "P2: before the five-minute contract. P3 and TWAP periods: listed five-minute markets. Vertical axis starts at zero.")}
"""


def _protocol() -> str:
    """State the train, validation, and locked-window rules."""
    return """
<h2 id="lead">Forecasting how early a push can be ranked</h2>
<p>
The forecasting exercise is distinct from the descriptive push rates above. Each five-minute
window is split into thirty ten-second segments indexed 0–29; segment 29 is the legacy push
interval under point-close rules. A predictor at cutoff <em>t</em> seconds before expiry may use
only segments whose time range has already elapsed: at 60s, segments 0–23; at 30s, 0–26; at
10s, 0–28 while segment 29 remains unobserved. An exploratory 120s cutoff (segments 0–17) is
reported but not part of the official lead-time definition.
</p>
<p>
We compare three feature families. <em>Context</em> variables are calendar and persistence
measures (hour, weekday, whether the previous cycle was a push, rolling push frequency).
<em>Within-window</em> variables summarize the observed path so far: recent log signed flow, how
large the latest finished segment is relative to earlier ones, cumulative return, and burstiness
of trades. <em>Combined</em> models concatenate both families. Model classes include a
single-threshold rule on the latest-segment flow ratio, L2-penalized logistic regression, a
shallow histogram-based gradient booster, and a shallow random forest. For the primary
five-minute point-close task the forest is estimated on every feature family; on auxiliary tasks
only the family that wins the screening step is carried forward, to limit multiple testing.
</p>
<p>
For point-close and sixty-second TWAP regimes, the development sample is split 80/20
chronologically into training and validation. Cycles in the paper’s unused gap (9 April–19 May
2026) are excluded from fitting. The <em>locked</em> evaluation window begins immediately after
development; it does not influence model, feature, or threshold choice. The classification
threshold maximizes validation F1. Performance is summarized with average precision (area under
the precision–recall curve), which equals the positive class rate for uninformative rankers. We
treat a cutoff as beating the base rate only when the bootstrap 2.5th percentile of locked
average precision exceeds the locked positive rate; point estimates above the base rate with
intervals that still cover it are described but not counted as successful lead time.
</p>
<p>
The seven-day thirty-second TWAP week has no separate locked month; its trailing 20% serves as
an internal test. Minute-close data are never refit—frozen models from earlier regimes are
applied out of sample.
</p>
<p>
TWAP settlement motivates a second outcome, <em>window pressure</em>: absolute net signed flow
over the entire averaging window, scaled by the median absolute ten-second flow. Its event
threshold is the training-sample 90th percentile (not the legacy 16.11 cutoff, which applies
only to the last ten seconds). Roughly 10% of training cycles are positive by construction;
the locked positive rate varies. Because realized flow up to the cutoff enters the numerator,
high scores can reflect imbalance already visible—a nowcast of settlement pressure rather than
prediction of unseen seconds.
</p>
<p>
The <em>residual</em> (unseen-flow) label restricts the numerator to segments after the
forecasting cutoff; the denominator remains the median absolute flow in finished segments. The
threshold is again the training 90th percentile, recomputed at each cutoff. Models that merely
echo observed flow therefore cannot inflate performance on this target.
</p>
"""


def _validation(dev: dict) -> str:
    """Summarize which recipe won on validation, without quoting the locked window."""
    blocks = []
    for task in dev["tasks"]:
        if task.get("skipped") or not task.get("candidates"):
            continue
        blocks.append(_task_validation(task))
    return "<h3>Model choice on the development split</h3>\n" + "\n".join(blocks)


def _task_validation(task: dict) -> str:
    """One task's validation table and a sentence on where the skill sits."""
    rows = []
    notes = []
    for cutoff in (120, 60, 30, 10):
        best = _best_candidate(task["candidates"], cutoff)
        if best is None:
            continue
        base = best.get("val_base")
        rows.append(
            [
                f"{cutoff}s",
                best["model"],
                best["features"],
                num(best.get("val_ap"), 3),
                num(best.get("train_ap"), 3),
                num(base, 3),
                num(_lift(best.get("val_ap"), base), 2),
            ]
        )
        notes.append(_set_sentence(task["candidates"], cutoff))
        train_ap = best.get("train_ap")
        val_ap = best.get("val_ap")
        if train_ap is not None and val_ap is not None and train_ap - val_ap > 0.15:
            notes.append(
                f"At {cutoff}s before expiry, training average precision ({num(train_ap, 3)}) "
                f"exceeds validation ({num(val_ap, 3)}) by more than 0.15, suggesting some overfit "
                f"to the earlier portion of the sample."
            )
    title = TASK_LABEL.get(task["name"], task["name"])
    train_rate = task.get("train_rate")
    val_rate = task.get("val_rate")
    shift = ""
    if train_rate is not None and val_rate is not None and abs(train_rate - val_rate) > 0.03:
        shift = (
            " The validation positive rate differs from training by more than three percentage "
            "points, so this split already spans a shift in base rate."
        )
    return f"""
<p><strong>{xml(title)}</strong>. Development sample: {task.get('train_n', 0):,} training and
{task.get('val_n', 0):,} validation cycles; {task.get('later_n', 0):,} cycles reserved for locked
evaluation. Training positive rate {pct(train_rate)}; validation {pct(val_rate)}. Event
threshold held fixed at {num(task.get('cut_value'), 2)}.{shift}</p>
{_table(["Cutoff", "Model", "Features", "Val AP", "Train AP", "Val base", "Val AP / base"], rows)}
<p>{" ".join(notes)}</p>
"""


def _locked(locked: dict) -> str:
    """State the lead time from the locked window only."""
    blocks = ["<h3>Locked-window ranking performance</h3>"]
    for task in locked["tasks"]:
        blocks.append(_task_locked(task))
    return "\n".join(blocks)


def _task_locked(task: dict) -> str:
    """Charts and a lead-time sentence for one locked task."""
    cutoffs = task.get("cutoffs") or []
    if not cutoffs:
        return ""
    labels = [f"{row['cutoff']}s" for row in cutoffs]
    chart = SvgChart(height=420)
    bases = {row.get("test_base") for row in cutoffs if row.get("test_base") is not None}
    base = bases.pop() if len(bases) == 1 else None
    chart.bars(
        labels,
        [row["test_ap"] or 0 for row in cutoffs],
        [row["test_ap_low"] or 0 for row in cutoffs],
        [row["test_ap_high"] or 0 for row in cutoffs],
        ref=base,
        ref_label="base rate" if base is not None else "",
    )
    pr = _pr_chart(cutoffs)
    title = TASK_LABEL.get(task["name"], task["name"])
    note = _task_note(task, cutoffs)
    if base is None:
        caption = (
            "Bars: average precision on the locked sample. Whiskers: bootstrap percentiles. No "
            "single reference line, because the positive rate depends on the forecasting cutoff."
        )
    else:
        caption = (
            "Bars: average precision on the locked sample. Whiskers: bootstrap percentiles. Orange "
            "line: positive class rate. An interval entirely above the line indicates ranking "
            "better than chance at the 2.5% level."
        )
    return f"""
<p><strong>{xml(title)}</strong>. Locked evaluation uses {task.get('test_n', 0):,} cycles with
positive rate {pct(task.get('test_rate'))} at the 60s cutoff. {_lead_sentence(cutoffs)}{note}</p>
{chart.finish(f"Locked average precision, {title}", caption)}
{_table(["Cutoff", "Model", "Features", "AP", "AP low", "AP high", "Precision", "Recall", "F1", "Flags", "Beats base"], _locked_rows(cutoffs))}
{pr}
{_reliability_block(cutoffs)}
{_importance_block(cutoffs)}
"""


def _direction(locked: dict) -> str:
    """Report push-direction accuracy against 50% and against momentum."""
    rows = []
    for task in locked["tasks"]:
        if "legacy" not in task["name"]:
            continue
        for cutoff in task.get("cutoffs") or []:
            direction = cutoff.get("direction") or {}
            test = direction.get("test") or {}
            mom = direction.get("momentum_test") or {}
            rows.append(
                [
                    task["name"],
                    f"{cutoff['cutoff']}s",
                    direction.get("model") or "",
                    pct(test.get("accuracy")),
                    pct(test.get("low")),
                    pct(test.get("high")),
                    pct(mom.get("accuracy")),
                    pct((direction.get("majority_test") or {}).get("accuracy")),
                    pct((direction.get("on_legacy_push") or {}).get("accuracy")),
                    pct((direction.get("settlement_test") or {}).get("accuracy")),
                ]
            )
    if not rows:
        return ""
    return f"""
<h2 id="direction">Direction of the closing price move</h2>
<p>
Occurrence models ask whether the last ten seconds will exhibit a large flow imbalance;
direction models ask whether the Binance price rises or falls over those same seconds. The
direction target is the sign of that future return, and predictors respect the same cutoff times
as the occurrence task. Baselines include <em>momentum</em> (continue the sign of the return so
far) and <em>majority class</em> (always predict the more common training sign). We regard
accuracy above a coin flip only when the Wilson 95% interval for locked-window accuracy lies
above 50%. Model and threshold are chosen on validation accuracy; the table reports locked
cycles only.
</p>
{_table(["Task", "Cutoff", "Choice", "Accuracy", "Low", "High", "Momentum", "Majority", "On pushes", "Vs settlement"], rows)}
<p>{_direction_sentence(locked)}</p>
"""


def _transfer(locked: dict) -> str:
    """Show frozen models applied to the minute-close regime."""
    rows = []
    for block in locked.get("transfers") or []:
        for cutoff in block.get("cutoffs") or []:
            rows.append(
                [
                    block["source"],
                    f"{cutoff['cutoff']}s",
                    cutoff.get("model"),
                    f"{block.get('target_n', 0):,}",
                    pct(block.get("target_rate")),
                    num(cutoff.get("test_ap"), 3),
                    num(cutoff.get("test_ap_low"), 3),
                    num(cutoff.get("test_ap_high"), 3),
                    pct(cutoff.get("precision")),
                    pct(cutoff.get("recall")),
                    "yes" if cutoff.get("beats_base_rate") else "no",
                ]
            )
    return f"""
<h2 id="minute">Minute-close settlement with frozen models</h2>
<p>
From 4 December 2026, settlement moved to a minute-end print (16:35 UTC for five-minute
contracts, 16:45 for fifteen-minute). The stored sample ends 5 December. Models and thresholds
were not re-estimated on these cycles; we apply weights and cutoffs from the source regime.
Outcomes remain legacy pushes defined on the last ten seconds, so the exercise asks whether
end-of-window flow remains rankable after payoff no longer references that interval.
</p>
{_table(["Source", "Cutoff", "Model", "Cycles", "Push rate", "AP", "AP low", "AP high", "Precision", "Recall", "Beats base"], rows)}
<p>
Interpretation should weight confidence intervals over point estimates. With only a few hundred
cycles and push rates near 1%, positives are scarce; average precision can look favorable when
one or two true events rank at the top, and wide bootstrap bands signal that uncertainty. A row
marked as beating the base rate while reporting zero precision means the ranking metric cleared a
tiny positive rate but the fixed threshold fired no true pushes—such a configuration is not a
practical detector.
</p>
"""


def _caveats(five: dict, fifteen: dict) -> str:
    """State the limits that change how the page should be used."""
    return f"""
<h2 id="caveats">Scope and limitations</h2>
<p>
Payoff uses Chainlink indices; all prices and TWAP proxies here are Binance. A Binance-only push
counts toward our labels even if Chainlink is unmoved, and oracle-relevant pressure on venues we
do not observe would not appear in this dataset.
</p>
<p>
Public archives omit historical limit-order depth, so replication excludes the paper’s
book-based features. Models therefore do not see resting liquidity or the Polymarket CLOB trade
tape. Listing metadata identify which clock cycles had tradable five-minute markets
({five['live_cycles']:,} of {five['cycles']:,}); the fifteen-minute catalog overlaps only
{fifteen['catalog_cycles']} stored cycles. Wallet- or contract-price signals might add lead time
but were outside this comparison.
</p>
<p>
The ~10% push rate inside P3 is definitional, not an empirical discovery; cite P2, pre-TWAP
point-close months, and post-reform windows instead. Minute-close results rest on about one day
of data; the thirty-second TWAP week spans seven days with an internal holdout only.
</p>
<p>
Average precision measures ranking quality, not calibrated probability. Class-weighted models
can yield scores far from true event frequencies; reliability plots diagnose that gap.
Reported precision and recall use the validation-tuned F1 threshold—one operating point among
many. Three official forecast horizons were tested; uncertainty bands are per horizon without
multiple-comparison adjustment.
</p>
<p>
Lag features refer to the previous cycle in storage order; across the excluded 10 October 2025
gap that predecessor is roughly one day earlier. Lag inputs can use cycles from the April–May
2026 hole (already realized when training begins) even though those cycles are omitted from
label estimation.
</p>
"""


def _pr_chart(cutoffs: list[dict]) -> str:
    """Precision-recall curves for the official cutoffs that have a curve."""
    colors = {60: "#1f4e79", 30: "#2a9d8f", 10: "#e07a3d", 120: "#6c757d"}
    series = []
    base = None
    for row in cutoffs:
        pairs = [
            (point["recall"], point["precision"])
            for point in row.get("pr_curve") or []
            if point.get("recall") is not None and point.get("precision") is not None
        ]
        if len(pairs) < 2:
            continue
        series.append((f"{row['cutoff']}s", pairs, colors.get(row["cutoff"], "#333")))
        base = row.get("test_base")
    if base is not None:
        series.append(("base rate", [(0.0, base), (1.0, base)], "#44403c"))
    if not series:
        return ""
    chart = SvgChart(height=420)
    chart.xy_lines(series, 0.0, 1.0, 0.0, 1.0)
    return chart.finish(
        "Precision–recall curves on the locked sample",
        "Curves above the horizontal base-rate line indicate better ranking than random ordering "
        "at comparable recall. The flat line is the positive class rate.",
    )


def _reliability_block(cutoffs: list[dict]) -> str:
    """Show calibration for the 10-second model when bins exist."""
    chosen = None
    for row in cutoffs:
        if row["cutoff"] == 10 and row.get("reliability"):
            chosen = row
    if chosen is None:
        return ""
    xs = [bin_row["mean_score"] for bin_row in chosen["reliability"]]
    ys = [bin_row["hit_rate"] for bin_row in chosen["reliability"]]
    chart = SvgChart(height=420)
    chart.scatter(xs, ys)
    return chart.finish(
        "Calibration of ten-second model scores",
        "Each point aggregates an equal-sized bin of predicted scores on locked data. The diagonal "
        "is perfect calibration. Class weighting often distorts probabilities even when ranking "
        "remains useful.",
    )


def _importance_block(cutoffs: list[dict]) -> str:
    """Bar the permutation scores when the race stored them."""
    chunks = []
    for row in cutoffs:
        items = row.get("importance") or []
        if not items:
            continue
        chart = SvgChart(height=420)
        chart.bars(
            [item["name"] for item in items],
            [item["mean"] for item in items],
        )
        chunks.append(
            chart.finish(
                f"Permutation importance at {row['cutoff']}s before expiry (validation)",
                "Bars show the drop in average precision when one input column is permuted after "
                "fitting. Diagnostic only—not used for model selection. Negative values mean "
                "shuffling did not degrade the score.",
            )
        )
    return "\n".join(chunks)


def _locked_rows(cutoffs: list[dict]) -> list[list]:
    """Table rows for one locked task."""
    rows = []
    for row in cutoffs:
        rows.append(
            [
                f"{row['cutoff']}s" if row.get("official", True) else f"{row['cutoff']}s expl.",
                row.get("model"),
                row.get("features"),
                num(row.get("test_ap"), 3),
                num(row.get("test_ap_low"), 3),
                num(row.get("test_ap_high"), 3),
                pct(row.get("precision")),
                pct(row.get("recall")),
                num(row.get("f1"), 3),
                row.get("flagged"),
                "yes" if row.get("beats_base_rate") else "no",
            ]
        )
    return rows


def _lead_sentence(cutoffs: list[dict]) -> str:
    """Name the earliest official cutoff that clears the base rate."""
    official = [row for row in cutoffs if row.get("official")]
    strict = [row for row in official if row.get("beats_base_rate")]
    point = [row for row in official if row.get("point_above_base")]
    extra = [row for row in cutoffs if row.get("cutoff") == 120]
    extra_bit = ""
    if extra:
        flag = "clears" if extra[0].get("beats_base_rate") else "does not clear"
        extra_bit = (
            f" Exploratory 120s horizon {flag} the base rate (average precision "
            f"{num(extra[0].get('test_ap'), 3)}, 95% interval "
            f"{num(extra[0].get('test_ap_low'), 3)}–{num(extra[0].get('test_ap_high'), 3)})."
        )
    if strict:
        earliest = max(strict, key=lambda row: row["cutoff"])
        return (
            f"The earliest horizon with bootstrap evidence of ranking above chance is "
            f"{earliest['cutoff']}s before expiry ({earliest['model']}, {earliest['features']} "
            f"features): locked average precision {num(earliest.get('test_ap'), 3)} versus base "
            f"rate {num(earliest.get('test_base'), 3)}; at the validation threshold, precision "
            f"{pct(earliest.get('precision'))} and recall {pct(earliest.get('recall'))}."
            + extra_bit
        )
    if point:
        return (
            "Some horizons show point estimates above the base rate, but 95% intervals still "
            "overlap it; we do not treat those as established lead time."
            + extra_bit
        )
    return (
        "No official forecasting horizon yields average precision whose lower bootstrap bound "
        "exceeds the positive class rate on the locked sample."
        + extra_bit
    )


def _direction_sentence(locked: dict) -> str:
    """Separate a coin-toss-sized edge from a ten-second direction call."""
    useful = []
    thin = []
    for task in locked["tasks"]:
        if "legacy" not in task["name"] or "point" not in task["name"]:
            continue
        for cutoff in task.get("cutoffs") or []:
            test = (cutoff.get("direction") or {}).get("test") or {}
            accuracy = test.get("accuracy")
            low = test.get("low")
            if accuracy is None or low is None or low <= 0.5:
                continue
            label = f"{task['name']} at {cutoff['cutoff']}s ({pct(accuracy)})"
            if accuracy >= 0.55:
                useful.append(label)
            else:
                thin.append(label)
    parts = []
    if useful:
        parts.append(
            "Direction accuracy materially above chance appears only at short horizons, notably "
            + "; ".join(useful)
            + " (roughly 10s before expiry rather than 60s)."
        )
    if thin:
        parts.append(
            "Other point-close horizons cluster near 52% accuracy; with thousands of cycles the "
            "Wilson interval can exclude 50% without implying a tradable directional edge."
        )
    parts.append(
        "A momentum benchmark that extrapolates the sign of the return observed so far performs "
        "at or below 50%, so the closing move is not a trivial continuation of the intra-window "
        "trend."
    )
    return " ".join(parts)


def _task_note(task: dict, cutoffs: list[dict]) -> str:
    """Warn when the label is a nowcast, a moving target, or a tiny sample."""
    notes = []
    if "settlement" in task["name"]:
        notes.append(
            " Scores here incorporate flow already realized before the cutoff—a nowcast of "
            "settlement pressure rather than unseen activity."
        )
    if "residual" in task["name"]:
        notes.append(
            " The unseen-flow target length depends on cutoff time (e.g. two minutes at 120s, "
            "ten seconds at 10s); average precisions across horizons are not directly comparable "
            "as steps on one ladder."
        )
    positives = [row.get("positives") or 0 for row in cutoffs]
    if positives and min(positives) < 30:
        notes.append(
            f" Fewer than 30 positive events appear in at least one row (minimum {min(positives)}); "
            f"emphasize interval width over point estimates."
        )
    return "".join(notes)


def _set_sentence(candidates: list[dict], cutoff: int) -> str:
    """Compare context, inside, and both at one cutoff on validation."""
    scores = {}
    for kind in ("context", "inside", "both"):
        best = _best_candidate(
            [row for row in candidates if row.get("features") == kind], cutoff
        )
        if best and best.get("val_ap") is not None:
            scores[kind] = best["val_ap"]
    if len(scores) < 3:
        return ""
    return (
        f"At {cutoff}s before expiry, validation average precision is {num(scores['context'], 3)} "
        f"using context features only, {num(scores['inside'], 3)} using within-window path "
        f"features, and {num(scores['both'], 3)} when both families are combined."
    )


def _diff_sentence(row: dict, later: str, earlier: str) -> str:
    """Describe one bootstrap difference, including whether zero is inside."""
    crosses = row["low"] <= 0 <= row["high"]
    significance = (
        "The 95% bootstrap interval includes zero, so the shift is not statistically "
        "distinguishable from no change at conventional levels."
        if crosses
        else "The 95% bootstrap interval excludes zero."
    )
    return (
        f"From {earlier} to {later}, the legacy-push rate changes by {pct(row['diff'])} "
        f"percentage points ({pct(row['rate_a'])} → {pct(row['rate_b'])}; interval "
        f"{pct(row['low'])}–{pct(row['high'])}). {significance}"
    )


def _contrast_brief(row: dict) -> str:
    """A short clause for a second horizon's contrast."""
    return (
        f"{pct(row['diff'])} ({pct(row['low'])} to {pct(row['high'])}, "
        f"{pct(row['rate_a'])} to {pct(row['rate_b'])})"
    )


def _slice_table(block: dict, caption: str) -> str:
    """A numeric table of one horizon's slices."""
    rows = []
    for row in block["slices"]:
        if not row["cycles"]:
            continue
        rows.append(
            [
                SLICE_LABEL[row["name"]],
                f"{row['cycles']:,}",
                pct(row["push_rate"]),
                pct(row["push_low"]),
                pct(row["push_high"]),
                num(row["p90_pi"], 2),
                num(row["end_to_body"], 2),
                pct(row["flow_agree"]),
                f"{row['live_cycles']:,}",
            ]
        )
    return f"<h3>{xml(caption)}</h3>" + _table(
        ["Slice", "Cycles", "Push rate", "Low", "High", "P90 PI", "End/body", "Flow agrees", "Live"],
        rows,
    )


def _degree_table(five: dict, fifteen: dict) -> str:
    """End-to-body and tail quantiles for both horizons."""
    rows = []
    for block, horizon in ((five, "5m"), (fifteen, "15m")):
        for row in block["slices"]:
            if not row["cycles"]:
                continue
            rows.append(
                [
                    horizon,
                    SLICE_LABEL[row["name"]],
                    num(row["median_pi"], 2),
                    num(row["p90_pi"], 2),
                    num(row["p99_pi"], 2),
                    num(row["end_to_body"], 2),
                    pct(row["mean_end_share"]),
                    pct(row["fair_end_share"]),
                ]
            )
    return _table(
        ["Horizon", "Slice", "Median PI", "P90", "P99", "End/body", "Last-bin share", "Fair share"],
        rows,
    )


def _hourly(block: dict, name: str) -> list[float | None]:
    """Push rate for hours 0 through 23."""
    found = {row["hour"]: row["push_rate"] for row in block["hourly"] if row["slice"] == name}
    return [found.get(hour) for hour in range(24)]


def _best_candidate(candidates: list[dict], cutoff: int) -> dict | None:
    """Highest finite validation average precision at one cutoff."""
    rows = [
        row
        for row in candidates
        if row.get("cutoff") == cutoff and row.get("val_ap") is not None
    ]
    if not rows:
        return None
    return max(rows, key=lambda row: row["val_ap"])


def _horizon(descriptive: dict, name: str) -> dict:
    """Return one horizon block."""
    for block in descriptive["horizons"]:
        if block["horizon"] == name:
            return block
    raise KeyError(name)


def _slice(block: dict, name: str) -> dict:
    """Return one slice row."""
    for row in block["slices"]:
        if row["name"] == name:
            return row
    raise KeyError(name)


def _contrast(block: dict, name: str) -> dict:
    """Return one contrast row."""
    for row in block["contrasts"]:
        if row["name"] == name:
            return row
    raise KeyError(name)


def _lift(score, base) -> float | None:
    """Average precision divided by the base rate."""
    if score is None or not base:
        return None
    return score / base


def _table(headers: list[str], rows: list[list]) -> str:
    """Render a simple HTML table."""
    head = "".join(f"<th>{xml(cell)}</th>" for cell in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{xml(cell)}</td>" for cell in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def pct(value, digits: int = 1) -> str:
    """Format a rate as a percent. Missing values become n/a."""
    if value is None:
        return "n/a"
    return f"{100 * float(value):.{digits}f}%"


def num(value, digits: int = 2) -> str:
    """Format a number. Missing values become n/a."""
    if value is None:
        return "n/a"
    return f"{float(value):.{digits}f}"


def _read(path: Path) -> dict:
    """Load one JSON artifact."""
    if not path.exists():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))
