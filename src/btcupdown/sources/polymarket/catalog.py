"""Collect Polymarket BTC up/down market rows for a date window."""

from datetime import date, datetime, time, timedelta, timezone

from btcupdown.config import PolymarketSeriesSpec, ProjectPaths
from btcupdown.http.json_client import RetryingJsonClient
from btcupdown.parse.time_units import UtcDateWindow, parse_iso_utc
from btcupdown.sources.polymarket.keyset_pager import GammaKeysetPager
from btcupdown.sources.polymarket.market_row import PolymarketMarketMapper
from btcupdown.storage.parquet_store import ParquetTableStore
from btcupdown.storage.schemas import POLYMARKET_MARKETS


def prefer_ascending(
    spec: PolymarketSeriesSpec,
    window: UtcDateWindow,
    today: date,
) -> bool:
    """Return True when paging from the series origin is the shorter walk.

    observed_origin is a hint from 2026-12-06. It is not a data filter.
    A recent window pages from the newest event backward.
    """
    origin = datetime.combine(spec.observed_origin, time.min, tzinfo=timezone.utc)
    now = datetime.combine(today, time.min, tzinfo=timezone.utc)
    from_origin = abs((window.start - origin).total_seconds())
    from_now = abs((now - window.end_exclusive).total_seconds())
    return from_origin <= from_now


class PolymarketCatalogCollector:
    """Store market metadata for one horizon and one UTC window.

    Closed events supply settled markets.
    A short open-event scan adds a market that ended but is not marked closed.
    Rows merge into one parquet file per horizon, keyed by slug.
    """

    def __init__(
        self,
        client: RetryingJsonClient,
        paths: ProjectPaths,
        log,
        store: ParquetTableStore | None = None,
    ) -> None:
        self._pager = GammaKeysetPager(client, log)
        self._mapper = PolymarketMarketMapper()
        self._paths = paths
        self._log = log
        self._store = store or ParquetTableStore()

    def collect(
        self,
        spec: PolymarketSeriesSpec,
        window: UtcDateWindow,
        today: date,
    ) -> list[dict]:
        """Return the market rows whose end falls inside the window."""
        ascending = prefer_ascending(spec, window, today)
        self._log.info(f"polymarket {spec.horizon} ascending={ascending}")
        rows = self._walk(spec, window, closed=True, ascending=ascending, max_pages=None)
        rows.extend(self._walk_open(spec, window))
        unique = self._prefer_closed(rows)
        self._write(spec, unique)
        self._log.info(f"polymarket {spec.horizon} markets in range: {len(unique)}")
        return unique

    def _walk_open(self, spec: PolymarketSeriesSpec, window: UtcDateWindow) -> list[dict]:
        """Read markets that ended but are not marked closed.

        closed=false also lists markets that have not started.
        Those rows sort to the front when the walk is newest first.
        The walk skips them and keeps a market that has already ended.
        A window that ended more than two days ago skips this scan.
        """
        now = datetime.now(timezone.utc)
        if window.end_exclusive < now - timedelta(days=2):
            return []
        self._log.info(f"polymarket {spec.horizon} scanning markets that are not closed")
        return self._walk(
            spec,
            window,
            closed=False,
            ascending=False,
            max_pages=10,
            require_ended=True,
        )

    def _walk(
        self,
        spec: PolymarketSeriesSpec,
        window: UtcDateWindow,
        closed: bool,
        ascending: bool,
        max_pages: int | None,
        require_ended: bool = False,
    ) -> list[dict]:
        """Page until the sort order leaves the window."""
        found: list[dict] = []
        now = datetime.now(timezone.utc)
        for event in self._pager.iter_events(
            spec.series_slug, closed, ascending, max_pages
        ):
            row = self._safe_row(event, spec)
            if row is None:
                continue
            action = self._action(row, window, ascending, require_ended, now)
            if action == "stop":
                break
            if action == "keep":
                found.append(row)
        return found

    def _action(
        self,
        row: dict,
        window: UtcDateWindow,
        ascending: bool,
        require_ended: bool,
        now: datetime,
    ) -> str:
        """Return stop, skip, or keep for one event.

        A market that has not ended is skipped on a newest-first walk.
        The same market stops an oldest-first walk, because later rows end later.
        """
        end = parse_iso_utc(row["event_end_iso"])
        if require_ended and end >= now:
            return "stop" if ascending else "skip"
        kind = window.classify(end)
        if ascending and kind == "after":
            return "stop"
        if not ascending and kind == "before":
            return "stop"
        if kind == "inside":
            return "keep"
        return "skip"

    def _safe_row(self, event: dict, spec: PolymarketSeriesSpec) -> dict | None:
        """Map one event, and skip a row the parser cannot read."""
        try:
            return self._mapper.to_row(event, spec)
        except (KeyError, TypeError, ValueError) as exc:
            self._log.info(f"skip event {event.get('slug')}: {exc}")
            return None

    def _prefer_closed(self, rows: list[dict]) -> list[dict]:
        """Keep one row per slug. A closed row replaces an open row."""
        by_slug: dict[str, dict] = {}
        for row in rows:
            current = by_slug.get(row["slug"])
            if current is None or row["closed"]:
                by_slug[row["slug"]] = row
        return [by_slug[slug] for slug in sorted(by_slug)]

    def _write(self, spec: PolymarketSeriesSpec, rows: list[dict]) -> None:
        """Merge this window into the horizon catalog."""
        if not rows:
            return
        path = (
            self._paths.polymarket_markets
            / f"horizon={spec.horizon}"
            / "markets.parquet"
        )
        self._store.merge_by_key(path, rows, POLYMARKET_MARKETS, "slug")
