"""The background poll: positions, filters, routes, and backoff.

One thread runs :meth:`Poller.run`. Every poll fetches positions, keeps the
candidates near home, spends up to ``lookups_per_poll`` route lookups on uncached
callsigns nearest the rounded point (D-007), and publishes a new immutable
:class:`Snapshot`.
Readers (the draw loop, the phone) call :meth:`Poller.snapshot`, which takes the
lock only to read one reference.

A failed position fetch, or an unexpected error in a poll, keeps the last flights
and their fetch time, records the error, and doubles the wait from ``interval`` up
to ``MAX_BACKOFF_SECONDS``; a good fetch resets it. A failed route lookup is reported separately and never discards
positions.
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any, Callable

from . import adsb, fetch, filters as flight_filters, geo, routes
from .filters import Filters, Flight

POLL_SECONDS = 10.0
MAX_BACKOFF_SECONDS = 300.0
MAX_DOUBLINGS = 16  # past MAX_BACKOFF_SECONDS already; stops 2**n growing in a long outage


def log(message: str) -> None:
    print(f"Flight tracker: {message}", flush=True)


@dataclass(frozen=True)
class Snapshot:
    flights: tuple[Flight, ...] = ()
    fetched_at: float | None = None  # poller clock time of the positions shown
    last_error: str | None = None  # the last position fetch's error, None after a good one
    route_error: str | None = None  # the last route lookup's error, None after a good poll

    def age(self, now: float) -> float | None:
        return None if self.fetched_at is None else max(0.0, now - self.fetched_at)


class Poller:
    def __init__(
        self,
        home: geo.Home,
        filters: Filters,
        *,
        get_json: Callable[[str], Any] | None = None,
        cache: routes.RouteCache | None = None,
        clock: Callable[[], float] = time.monotonic,
        interval: float = POLL_SECONDS,
        lookups_per_poll: int = routes.LOOKUPS_PER_POLL,
        out: Callable[[str], None] = log,
    ) -> None:
        self.home = home
        self.filters = filters
        self._get_json = get_json
        self._clock = clock
        self.cache = cache if cache is not None else routes.RouteCache(clock=clock)
        self.interval = float(interval)
        self.lookups_per_poll = lookups_per_poll
        self._log = out
        self._failures = 0
        self._lock = threading.Lock()
        self._snapshot = Snapshot()

    def snapshot(self) -> Snapshot:
        with self._lock:
            return self._snapshot

    def poll_once(self) -> float:
        """One poll; returns the seconds to wait before the next one."""

        previous = self.snapshot()
        try:
            aircraft = adsb.parse_point(self._fetch(adsb.point_url(self.home, self.filters.radius_km)))
        except fetch.FetchError as exc:
            return self._failed(f"positions failed: {exc}", str(exc))
        fetched_at = self._clock()
        if previous.last_error is not None:
            self._log("positions back")
        self._failures = 0
        route_error = routes.look_up(
            flight_filters.lookup_order(self.home, aircraft, self.filters),
            self.cache,
            self._fetch,
            budget=self.lookups_per_poll,
        )
        if route_error is not None and route_error != previous.route_error:
            self._log(f"route lookup failed: {route_error}")
        nearby = flight_filters.candidates(self.home, aircraft, self.filters)
        shown = flight_filters.flights(nearby, self.cache.get, self.filters)
        self._publish(Snapshot(shown, fetched_at, None, route_error))
        return self.interval

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                delay = self.poll_once()
            except Exception as exc:  # a bug in one poll must not end the thread
                name = type(exc).__name__
                delay = self._failed(f"poll failed: {name}: {exc}", f"unexpected error ({name})")
            stop.wait(delay)

    def _failed(self, message: str, error: str) -> float:
        """Keep the last flights, record ``error``, and return the backed-off wait."""

        previous = self.snapshot()
        self._failures = min(self._failures + 1, MAX_DOUBLINGS)
        if previous.last_error != error:
            self._log(message)
        self._publish(Snapshot(previous.flights, previous.fetched_at, error, previous.route_error))
        return min(MAX_BACKOFF_SECONDS, self.interval * 2**self._failures)

    def _fetch(self, url: str) -> Any:
        return (self._get_json or fetch.get_json)(url)

    def _publish(self, snapshot: Snapshot) -> None:
        with self._lock:
            self._snapshot = snapshot
