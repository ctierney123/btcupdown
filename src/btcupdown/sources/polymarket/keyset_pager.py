"""Page Gamma events with the keyset cursor."""

from collections.abc import Iterator

from btcupdown.config import GAMMA_BASE
from btcupdown.http.json_client import RetryingJsonClient


class GammaKeysetPager:
    """Yield events from GET /events/keyset.

    The next page sends after_cursor.
    The API ignores a parameter named cursor.
    A repeated first slug means the cursor did not advance.
    max_pages stops a short supplemental scan.
    """

    def __init__(self, client: RetryingJsonClient, log) -> None:
        self._client = client
        self._log = log

    def iter_events(
        self,
        series_slug: str,
        closed: bool,
        ascending: bool,
        max_pages: int | None = None,
    ) -> Iterator[dict]:
        """Yield events in endDate order."""
        cursor: str | None = None
        previous_first: str | None = None
        page_number = 0
        while True:
            if max_pages is not None and page_number >= max_pages:
                return
            payload = self._fetch_page(series_slug, closed, ascending, cursor)
            events = payload.get("events") or []
            if not events:
                return
            first_slug = str(events[0].get("slug"))
            if first_slug == previous_first:
                raise RuntimeError(
                    "Gamma keyset repeated a page. after_cursor did not advance."
                )
            previous_first = first_slug
            page_number += 1
            self._log.info(
                f"gamma {series_slug} closed={closed} page={page_number} "
                f"first={first_slug}"
            )
            for event in events:
                yield event
            cursor = payload.get("next_cursor")
            if not cursor or len(events) < 100:
                return

    def _fetch_page(
        self,
        series_slug: str,
        closed: bool,
        ascending: bool,
        cursor: str | None,
    ) -> dict:
        """Request one keyset page."""
        params = {
            "series_slug": series_slug,
            "closed": "true" if closed else "false",
            "limit": "100",
            "order": "endDate",
            "ascending": "true" if ascending else "false",
        }
        if cursor:
            params["after_cursor"] = cursor
        payload = self._client.get_json(f"{GAMMA_BASE}/events/keyset", params)
        if not isinstance(payload, dict):
            raise RuntimeError("Gamma keyset returned a list, not an object")
        return payload
