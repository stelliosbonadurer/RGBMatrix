"""Which screen the panel shows, and whose card (flight-tracker D-009 to D-011).

:meth:`Display.frame` takes the poller's latest snapshot each frame. Data older than
``STALE_SECONDS`` is offline, never cards; before the first good poll it is
connecting, or offline once a poll has failed. Otherwise the nearest
``max_flights`` take turns, nearest first, each for ``display_seconds``; a hex
that appears twice counts once, at its nearest. The card shown is kept by aircraft
hex, so its numbers follow each new snapshot; when it leaves the nearest few, the
flight that moved into its place is shown next.
Route errors don't change the screen. :func:`screen` and :func:`taking_turns` are
the same rules for the phone's view (``live.py``), from the snapshot alone.
"""

from __future__ import annotations

from datetime import tzinfo

from . import render
from .poller import Snapshot

STALE_SECONDS = 60.0
SCREENS = ("card", "quiet", "offline", "connecting", "no_home")


def screen(snapshot: Snapshot, now: float) -> str:
    """Which screen the panel shows for ``snapshot`` (``no_home`` is decided by main.py)."""

    age = snapshot.age(now)
    if age is None or age > STALE_SECONDS:
        return "connecting" if age is None and snapshot.last_error is None else "offline"
    return "card" if snapshot.flights else "quiet"


def taking_turns(flights: tuple, limit: int) -> list:
    """The flights whose cards take turns: the first ``limit`` with distinct hex codes
    (the list is nearest first)."""

    seen: set[str] = set()
    kept = []
    for flight in flights:
        if flight.aircraft.hex not in seen:
            seen.add(flight.aircraft.hex)
            kept.append(flight)
            if len(kept) == limit:
                break
    return kept


class Display:
    def __init__(self, *, max_flights: int, display_seconds: float, radius_km: float,
                 zone: tzinfo | None = None, units: str = "aviation") -> None:
        if max_flights < 1 or display_seconds <= 0:
            raise ValueError("max_flights and display_seconds must be positive")
        if units not in render.UNITS:
            raise ValueError(f"units must be one of {', '.join(render.UNITS)}")
        self.units = units
        self.max_flights = max_flights
        self.display_seconds = float(display_seconds)
        self.radius_km = radius_km
        self.zone = zone
        self._hex: str | None = None  # the aircraft whose card is up
        self._index = 0  # its place in the rotation
        self._until = 0.0  # when its card's time is up, on the snapshot's clock

    def frame(self, snapshot: Snapshot, now: float, wall: float, width: int = 64) -> list[render.Op]:
        """``now`` is the poller's clock (ages, card times); ``wall`` is epoch time for the clock."""

        chosen = screen(snapshot, now)
        if chosen != "card":
            self._hex = None
        if chosen == "connecting":
            return render.connecting(width)
        if chosen == "offline":
            return render.offline(snapshot.age(now), snapshot.last_error, wall, self.zone, width)
        if chosen == "quiet":
            return render.quiet(wall, self.radius_km, self.zone, width, self.units)
        shown = taking_turns(snapshot.flights, self.max_flights)
        index = self._pick([f.aircraft.hex for f in shown], now)
        return render.card(shown[index], index + 1, len(shown), self._until - now, self.display_seconds,
                           width, self.units)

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
