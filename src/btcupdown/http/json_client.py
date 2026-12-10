"""JSON GET client with a pause and retries."""

import time

import requests

from btcupdown.config import USER_AGENT
from btcupdown.http.errors import MissingResource


class RetryingJsonClient:
    """GET JSON from a public API.

    The client waits a minimum interval between calls.
    It retries a network error, a 429, and a 5xx response.
    It does not retry a 404.
    """

    def __init__(
        self,
        min_interval_seconds: float = 0.2,
        attempts: int = 5,
        timeout_seconds: float = 60,
    ) -> None:
        self._min_interval = min_interval_seconds
        self._attempts = attempts
        self._timeout = timeout_seconds
        self._last_call = 0.0
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "User-Agent": USER_AGENT,
            }
        )

    def get_json(self, url: str, params: dict | None = None) -> dict | list:
        """Return the decoded JSON body.

        params become the query string.
        The last error is raised when every attempt fails.
        """
        last_error: Exception | None = None
        for attempt in range(self._attempts):
            self._wait_turn()
            try:
                response = self._session.get(
                    url, params=params, timeout=self._timeout
                )
            except requests.RequestException as exc:
                last_error = exc
                self._sleep_backoff(attempt, None)
                continue
            if response.status_code == 404:
                raise MissingResource(response.url)
            if response.status_code == 429 or response.status_code >= 500:
                last_error = RuntimeError(
                    f"HTTP {response.status_code} for {response.url}"
                )
                self._sleep_backoff(attempt, response)
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError(f"GET failed for {url}") from last_error

    def _wait_turn(self) -> None:
        """Sleep until the minimum interval has passed."""
        elapsed = time.monotonic() - self._last_call
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_call = time.monotonic()

    def _sleep_backoff(self, attempt: int, response: requests.Response | None) -> None:
        """Sleep before the next attempt.

        A Retry-After header wins over the exponential pause.
        The pause starts at one second and doubles each attempt.
        """
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                time.sleep(int(retry_after))
                return
        time.sleep(float(2**attempt))
