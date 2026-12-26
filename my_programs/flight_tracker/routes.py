"""Routes and airline names from adsbdb, cached in memory (D-004, D-005).

One ``GET /v0/callsign/{callsign}`` per new callsign. A route is kept
``KNOWN_SECONDS``, an unknown callsign (404) ``UNKNOWN_SECONDS``; a callsign whose
lookup failed is skipped for ``FAILED_RETRY_SECONDS`` so it can't block the rest. adsbdb's route data may not be republished, so nothing here is written to
disk and the tests use made-up answers.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import time
from typing import Any, Callable, Iterable

from .adsb import CALLSIGN
from .fetch import FetchError, NotFound

BASE_URL = "https://api.adsbdb.com/v0/callsign"
KNOWN_SECONDS = 12 * 3600.0
UNKNOWN_SECONDS = 3600.0
FAILED_RETRY_SECONDS = 60.0
MAX_ENTRIES = 2000
LOOKUPS_PER_POLL = 4
TEXT_LIMIT = 40


@dataclass(frozen=True)
class Airport:
    iata: str | None
    icao: str | None
    name: str | None
    city: str | None


@dataclass(frozen=True)
class Route:
    flight_number: str | None  # IATA form, e.g. BA83 for BAW83
    airline: str | None
    origin: Airport | None
    destination: Airport | None


def callsign_url(callsign: str) -> str:
    if not CALLSIGN.fullmatch(callsign):
        raise ValueError("not a callsign")
    return f"{BASE_URL}/{callsign}"


def parse_callsign(document: Any) -> Route | None:
    """The route in an adsbdb answer, or None when the answer has none."""

    response = document.get("response") if isinstance(document, dict) else None
    if response is None:
        raise FetchError("route answer has no response")
    route = response.get("flightroute") if isinstance(response, dict) else None
    if not isinstance(route, dict):
        return None
    airline = route.get("airline")
    parsed = Route(
        flight_number=_text(route.get("callsign_iata")),
        airline=_text(airline.get("name")) if isinstance(airline, dict) else None,
        origin=_airport(route.get("origin")),
        destination=_airport(route.get("destination")),
    )
    return None if parsed == Route(None, None, None, None) else parsed


def _airport(value: Any) -> Airport | None:
    if not isinstance(value, dict):
        return None
    airport = Airport(
        iata=_text(value.get("iata_code")),
        icao=_text(value.get("icao_code")),
        name=_text(value.get("name")),
        city=_text(value.get("municipality")),
    )
    return None if airport == Airport(None, None, None, None) else airport


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:TEXT_LIMIT] if value and value.isprintable() else None


class RouteCache:
    """Callsign → route, or → None for an unknown callsign. Not thread-safe: the poller owns it."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        known_seconds: float = KNOWN_SECONDS,
        unknown_seconds: float = UNKNOWN_SECONDS,
        failed_retry_seconds: float = FAILED_RETRY_SECONDS,
        max_entries: int = MAX_ENTRIES,
    ) -> None:
        self._clock = clock
        self._known_seconds = known_seconds
        self._unknown_seconds = unknown_seconds
        self._failed_retry_seconds = failed_retry_seconds
        self._max_entries = max_entries
        self._entries: OrderedDict[str, tuple[float, Route | None]] = OrderedDict()
        self._failed: dict[str, float] = {}  # callsign -> clock time it may be tried again

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, callsign: str) -> tuple[bool, Route | None]:
        """``(cached, route)``; a cached None means adsbdb doesn't know the callsign."""

        entry = self._entries.get(callsign)
        if entry is None:
            return False, None
        if entry[0] <= self._clock():
            del self._entries[callsign]
            return False, None
        return True, entry[1]

    def put(self, callsign: str, route: Route | None) -> None:
        keep = self._known_seconds if route is not None else self._unknown_seconds
        self._entries.pop(callsign, None)
        self._entries[callsign] = (self._clock() + keep, route)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
        self._failed.pop(callsign, None)

    def failed(self, callsign: str) -> None:
        now = self._clock()
        self._failed = {c: t for c, t in self._failed.items() if t > now}
        self._failed[callsign] = now + self._failed_retry_seconds

    def waiting(self, callsign: str) -> bool:
        """True while a failed lookup's retry time hasn't come."""

        return self._failed.get(callsign, 0.0) > self._clock()


def look_up(
    callsigns: Iterable[str],
    cache: RouteCache,
    get_json: Callable[[str], Any],
    *,
    budget: int = LOOKUPS_PER_POLL,
) -> str | None:
    """Fill the cache for the first ``budget`` uncached callsigns, in the order given.

    Stops at the first failure and returns its message, so a dead adsbdb costs one
    request per poll; the failed callsign then waits, so the next poll tries others.
    Returns None when every lookup it made worked.
    """

    for callsign in callsigns:
        if budget <= 0:
            break
        if cache.get(callsign)[0] or cache.waiting(callsign):
            continue
        budget -= 1
        try:
            route = parse_callsign(get_json(callsign_url(callsign)))
        except NotFound:
            route = None
        except FetchError as exc:
            cache.failed(callsign)
            return str(exc)
        cache.put(callsign, route)
    return None
