"""Which screen the panel shows, and whose card (flight-tracker D-009 to D-011).

:meth:`Display.frame` takes the poller's latest snapshot each frame. Data older than
``STALE_SECONDS`` is offline, never cards; before the first good poll it is
connecting, or offline once a poll has failed. Otherwise the nearest
``max_flights`` take turns, nearest first, each for ``display_seconds``; a hex
that appears twice counts once, at its nearest. The card shown is kept by aircraft
hex, so its numbers follow each new snapshot; when it leaves the nearest few, the
flight that moved into its place is shown next.
Route errors don't change the screen.
"""

from __future__ import annotations

from datetime import tzinfo

from . import render
from .poller import Snapshot

STALE_SECONDS = 60.0


class Display:
    def __init__(self, *, max_flights: int, display_seconds: float, radius_km: float,
                 zone: tzinfo | None = None) -> None:
        if max_flights < 1 or display_seconds <= 0:
            raise ValueError("max_flights and display_seconds must be positive")
        self.max_flights = max_flights
        self.display_seconds = float(display_seconds)
        self.radius_km = radius_km
        self.zone = zone
        self._hex: str | None = None  # the aircraft whose card is up
        self._index = 0  # its place in the rotation
        self._until = 0.0  # when its card's time is up, on the snapshot's clock

    def frame(self, snapshot: Snapshot, now: float, wall: float, width: int = 64) -> list[render.Op]:
        """``now`` is the poller's clock (ages, card times); ``wall`` is epoch time for the clock."""

        age = snapshot.age(now)
        if age is None or age > STALE_SECONDS:
            self._hex = None
            if age is None and snapshot.last_error is None:
                return render.connecting(width)
            return render.offline(age, snapshot.last_error, wall, self.zone, width)
        shown = _distinct(snapshot.flights, self.max_flights)
        if not shown:
            self._hex = None
            return render.quiet(wall, self.radius_km, self.zone, width)
        index = self._pick([f.aircraft.hex for f in shown], now)
        return render.card(shown[index], index + 1, len(shown), self._until - now, self.display_seconds, width)

    def _pick(self, hexes: list[str], now: float) -> int:
        if self._hex in hexes:
            current = hexes.index(self._hex)
            if now < self._until:
                self._index = current
                return current
            index = (current + 1) % len(hexes)
        elif self._hex is None:
            index = 0  # a new rotation starts with the nearest
        else:
            index = self._index if self._index < len(hexes) else 0  # it left: whoever took its place
        self._hex, self._index, self._until = hexes[index], index, now + self.display_seconds
        return index


def _distinct(flights: tuple, limit: int) -> list:
    """The first ``limit`` flights with distinct hex codes (the list is nearest first)."""

    seen: set[str] = set()
    kept = []
    for flight in flights:
        if flight.aircraft.hex not in seen:
            seen.add(flight.aircraft.hex)
            kept.append(flight)
            if len(kept) == limit:
                break
    return kept
