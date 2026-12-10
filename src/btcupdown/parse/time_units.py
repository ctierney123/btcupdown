"""Time parsing shared by the collectors."""

from datetime import date, datetime, time, timedelta, timezone


class EpochUnit:
    """Convert a Binance archive timestamp to whole seconds.

    Spot files from 2025-01-01 use microseconds.
    Older files use milliseconds.
    A value of 100 trillion or more is microseconds.
    A value of 100 billion or more is milliseconds.
    A smaller value is already seconds.
    """

    def to_seconds(self, raw_timestamp: int) -> int:
        """Return the UTC second that contains raw_timestamp."""
        if raw_timestamp >= 100_000_000_000_000:
            return raw_timestamp // 1_000_000
        if raw_timestamp >= 100_000_000_000:
            return raw_timestamp // 1_000
        return raw_timestamp


def parse_iso_utc(value: str) -> datetime:
    """Parse an ISO-8601 time and return UTC.

    A trailing Z is accepted.
    A naive value is read as UTC.
    """
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def to_unix_seconds(moment: datetime) -> int:
    """Return whole seconds since the UTC epoch."""
    return int(moment.timestamp())


class UtcDateWindow:
    """A UTC date range for contract expiries.

    The range starts at 00:00:00 on the start date.
    The range ends at 00:00:00 on the day after the end date.
    An expiry exactly at the start midnight belongs to the previous date.
    An expiry exactly at the end midnight belongs to this range.
    classify returns before, inside, or after.
    """

    def __init__(self, start_day: date, end_day: date) -> None:
        if end_day < start_day:
            raise ValueError("end date is before start date")
        self.start = datetime.combine(start_day, time.min, tzinfo=timezone.utc)
        self.end_exclusive = datetime.combine(
            end_day, time.min, tzinfo=timezone.utc
        ) + timedelta(days=1)

    def classify(self, moment: datetime) -> str:
        """Label an expiry time as before, inside, or after this window.

        moment equal to the start is before.
        moment equal to the end midnight is inside.
        """
        if moment <= self.start:
            return "before"
        if moment > self.end_exclusive:
            return "after"
        return "inside"
