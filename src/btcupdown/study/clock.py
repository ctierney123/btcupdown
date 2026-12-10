"""UTC clocks, settlement regimes, and feature cutoffs.

A cycle id is the window start, in unix seconds.
Each bin is 10 seconds.
The push bin is the last 10 seconds of the window.
"""

from __future__ import annotations

from datetime import datetime, timezone

BIN_SECONDS = 10
# Body bins stop 50 seconds before expiry.
# The next 40 seconds are a gap in the paper ratio.
# The last 10 seconds are the push bin.
BODY_END_BEFORE_EXPIRY = 50
PUSH_SECONDS = 10
# P3 90th percentile of PushIntensity, rebuilt on 2026-12-08.
PAPER_PUSH_CUT = 16.11
# The paper drops this UTC date from intra-cycle Binance figures.
EXCLUDED_DATE = (2025, 10, 10)
HORIZON_SECONDS = {"5m": 300, "15m": 900}
# Official lead-time cutoffs, in seconds before expiry.
# 120 is exploratory. It is not part of the success rule.
OFFICIAL_CUTOFFS = (60, 30, 10)
ALL_CUTOFFS = (120, 60, 30, 10)


def _unix(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    """Convert a UTC civil time to unix seconds."""
    moment = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
    return int(moment.timestamp())


# First 5-minute window the paper treats as a live contract.
LAUNCH_5M = _unix(2026, 2, 12)
# First 15-minute window the paper treats as a live contract.
LAUNCH_15M = _unix(2025, 10, 9)
# Last point-close window start for each horizon.
POINT_LAST = {"5m": _unix(2026, 8, 6, 23, 55), "15m": _unix(2026, 8, 6, 23, 45)}
# The 5-minute contract uses the 30-second stream for this week only.
TWAP30_LAST_5M = _unix(2026, 8, 13, 23, 55)
TWAP60_LAST = {"5m": _unix(2026, 12, 4, 16, 30), "15m": _unix(2026, 12, 4, 16, 30)}
MINUTE_FIRST = {"5m": _unix(2026, 12, 4, 16, 35), "15m": _unix(2026, 12, 4, 16, 45)}

# Development windows end here. Later cycles stay locked until the final score.
DEV_END = {
    ("5m", "point"): _unix(2026, 7, 1),
    ("15m", "point"): _unix(2026, 7, 1),
    ("5m", "twap60"): _unix(2026, 11, 1),
    ("15m", "twap60"): _unix(2026, 11, 1),
}
# Point-close fitting starts at the 5-minute launch, or the 15-minute launch.
DEV_START = {
    ("5m", "point"): LAUNCH_5M,
    ("15m", "point"): LAUNCH_15M,
    ("5m", "twap60"): _unix(2026, 8, 14),
    ("15m", "twap60"): _unix(2026, 8, 14),
}
# The paper leaves this span out of its estimates.
UNUSED_GAP_START = _unix(2026, 4, 9)
UNUSED_GAP_END = _unix(2026, 5, 20)


def horizon_seconds(horizon: str) -> int:
    """Return the window length in seconds."""
    return HORIZON_SECONDS[horizon]


def bin_count(horizon: str) -> int:
    """Return the number of 10-second bins in one window."""
    return horizon_seconds(horizon) // BIN_SECONDS


def body_bin_count(horizon: str) -> int:
    """Return how many leading bins form the paper body.

    The body ends 50 seconds before expiry.
    Those bins are the denominator of PushIntensity.
    The push bin is not in the body.
    """
    seconds = horizon_seconds(horizon) - BODY_END_BEFORE_EXPIRY
    return seconds // BIN_SECONDS


def completed_bin_count(horizon: str, seconds_before_expiry: int) -> int:
    """Count bins that have finished at this cutoff.

    The cutoff is a number of seconds before expiry.
    A bin counts only after its last second has arrived.
    At 10 seconds before expiry the push bin is still open.
    Features may use only the finished bins.
    """
    elapsed = horizon_seconds(horizon) - seconds_before_expiry
    if elapsed <= 0:
        return 0
    finished = elapsed // BIN_SECONDS
    return min(finished, bin_count(horizon))


def launch_unix(horizon: str) -> int:
    """Return the first window start the paper treats as live."""
    if horizon == "5m":
        return LAUNCH_5M
    return LAUNCH_15M


def settlement_regime(horizon: str, cycle_start: int) -> str:
    """Name the settlement rule for one window start.

    pre_contract means that horizon has not launched yet.
    point means the end print settles the contract.
    twap30 and twap60 mean a whole-window average settles it.
    minute means the last 60 seconds settle it.
    """
    if cycle_start < launch_unix(horizon):
        return "pre_contract"
    if cycle_start <= POINT_LAST[horizon]:
        return "point"
    if horizon == "5m" and cycle_start <= TWAP30_LAST_5M:
        return "twap30"
    if cycle_start <= TWAP60_LAST[horizon]:
        return "twap60"
    return "minute"


def paper_slice(horizon: str, cycle_start: int) -> str:
    """Name the paper calendar slice for one window start.

    The slice is a sample window from the paper.
    It is not the same thing as the settlement rule.
    The 15-minute contract does not use the 30-second stream.
    """
    regime = settlement_regime(horizon, cycle_start)
    if regime == "minute":
        return "minute_close"
    if regime == "twap30":
        return "twap30_week"
    if cycle_start < _unix(2025, 10, 9):
        return "p1"
    if cycle_start < LAUNCH_5M:
        return "p2"
    if cycle_start < UNUSED_GAP_START:
        return "p3"
    if cycle_start < UNUSED_GAP_END:
        return "gap"
    if cycle_start < _unix(2026, 8, 7):
        return "pre_twap"
    if cycle_start < _unix(2026, 8, 14):
        return "twap30_week"
    if cycle_start < _unix(2026, 11, 1):
        return "twap60_paper"
    return "twap60_late"


def is_excluded_day(year: int, month: int, day: int) -> bool:
    """Return true for the crash day the paper drops."""
    return (year, month, day) == EXCLUDED_DATE


def in_unused_gap(cycle_start: int) -> bool:
    """Return true for the span the paper does not estimate on."""
    return UNUSED_GAP_START <= cycle_start < UNUSED_GAP_END
