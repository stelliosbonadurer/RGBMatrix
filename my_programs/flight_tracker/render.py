"""What the panel shows, as drawing operations (no rgbmatrix import; flight-tracker D-012).

Four screens: a flight's card, the quiet clock, offline, and connecting. Each
returns a list of operations that ``panel.draw`` replays on the canvas, so tests
can check them on the Mac. Text uses the upstream BDF fonts: ``small`` 4x6,
``medium`` 5x8, and ``big`` 10x20, in capitals, ASCII plus the arrows and degree
sign both small fonts have. Units are aviation units (ft, kt, nm) until M3.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
import re
import textwrap
import unicodedata
from typing import Union

from . import geo
from .filters import Flight
from .routes import Airport

SMALL, MEDIUM, BIG = "small", "medium", "big"
CHAR_WIDTH = {SMALL: 4, MEDIUM: 5, BIG: 10}
# From the BDF files. DrawText(y) fills rows y - ascent .. y + descent - 1 (upstream DrawGlyph).
ASCENT = {SMALL: 5, MEDIUM: 7, BIG: 16}
DESCENT = {SMALL: 1, MEDIUM: 1, BIG: 4}
UP, DOWN, TO, DEGREE = "\u2191", "\u2193", "\u2192", "\u00b0"
SYMBOLS = frozenset((UP, DOWN, TO, DEGREE))
LEFT = 1  # card text starts one pixel in from the edge
LEVEL_FPM = 250  # slower climbs and descents show no arrow
ERRNO = re.compile(r"\[errno -?\d+\]", re.IGNORECASE)
ERROR_LINES = 3

Color = tuple[int, int, int]

YELLOW: Color = (255, 210, 40)
WHITE: Color = (255, 255, 255)
CYAN: Color = (70, 200, 255)
PINK: Color = (230, 90, 220)
GREEN: Color = (60, 230, 90)
ORANGE: Color = (255, 140, 30)
RED: Color = (255, 40, 40)
GREY: Color = (110, 110, 110)
DIM: Color = (45, 45, 45)


@dataclass(frozen=True)
class Text:
    font: str
    x: int
    baseline: int
    color: Color
    text: str


@dataclass(frozen=True)
class Rect:
    x0: int
    y0: int
    x1: int  # inclusive
    y1: int
    color: Color


Op = Union[Text, Rect]


def panel_text(text: str) -> str:
    """Capitals the fonts can draw: an accent becomes the plain letter, anything else goes."""

    kept = []
    for char in text.upper():
        if char in SYMBOLS:
            kept.append(char)
        else:
            kept.append(unicodedata.normalize("NFKD", char).encode("ascii", "ignore").decode())
    return "".join(c for c in "".join(kept) if c in SYMBOLS or c.isprintable())


def fit(text: str, font: str, room: int) -> str:
    return text[: max(0, room // CHAR_WIDTH[font])]


def line(font: str, baseline: int, color: Color, text: str, width: int = 64) -> Text:
    return Text(font, LEFT, baseline, color, fit(panel_text(text), font, width - LEFT))


def centered(font: str, baseline: int, color: Color, text: str, width: int = 64) -> Text:
    text = fit(panel_text(text), font, width)
    return Text(font, max(0, (width - len(text) * CHAR_WIDTH[font]) // 2), baseline, color, text)


def nautical(km: float) -> str:
    nm = km / geo.KM_PER_NM
    return f"{nm:.1f}NM" if nm < 10 else f"{nm:.0f}NM"


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}S"
    if seconds < 3600:
        return f"{seconds // 60}M"
    if seconds < 86400:
        return f"{seconds // 3600}H"
    return f"{seconds // 86400}D"


def _clock(wall: float, zone: tzinfo | None) -> datetime:
    return datetime.fromtimestamp(wall, zone)


def _hour_minute(at: datetime) -> str:
    return f"{at.hour % 12 or 12}:{at:%M}"


def _airport(airport: Airport | None) -> str:
    return (airport.iata or airport.icao or "?") if airport else "?"


def title(flight: Flight) -> str:
    """IATA flight number, else callsign, else registration, else the hex code."""

    plane, route = flight.aircraft, flight.route
    return (route.flight_number if route else None) or plane.callsign or plane.registration or plane.hex


def card(flight: Flight, index: int, count: int, remaining: float, hold: float,
         width: int = 64) -> list[Op]:
    """One flight, top to bottom: who, from where to where, airline, aircraft,
    altitude and climb, speed and track, distance and direction from home, and a bar
    for the time left on the card."""

    plane, route = flight.aircraft, flight.route
    counter = f"{index}/{count}"
    counter_x = width - len(counter) * CHAR_WIDTH[SMALL]
    ops: list[Op] = [
        Text(MEDIUM, LEFT, 7, YELLOW, fit(panel_text(title(flight)), MEDIUM, counter_x - 2 - LEFT)),
        Text(SMALL, counter_x, 6, GREY, counter),
    ]
    if route is not None and (route.origin or route.destination):
        ops.append(line(MEDIUM, 16, WHITE, f"{_airport(route.origin)}{TO}{_airport(route.destination)}", width))
    else:
        ops.append(line(MEDIUM, 16, GREY, "---", width))
    if route is not None and route.airline:
        ops.append(line(SMALL, 24, CYAN, route.airline, width))
    aircraft = " ".join(part for part in (plane.type_code, plane.registration) if part)
    if aircraft:
        ops.append(line(SMALL, 31, PINK, aircraft, width))
    ops += _altitude(flight, 38, width)
    motion = []
    if plane.ground_speed_kt is not None:
        motion.append(f"{round(plane.ground_speed_kt)}KT")
    if plane.heading_deg is not None:
        motion.append(f"{round(plane.heading_deg) % 360}{DEGREE}")
    if motion:
        ops.append(line(SMALL, 45, WHITE, " ".join(motion), width))
    ops.append(line(SMALL, 52, GREY, f"{nautical(flight.distance_km)} {flight.direction}", width))
    span = width - 2 * LEFT
    bar = int(span * max(0.0, min(1.0, remaining / hold))) if hold > 0 else 0
    if bar > 0:
        ops.append(Rect(LEFT, 61, LEFT + bar - 1, 61, DIM))
    return ops


def _altitude(flight: Flight, baseline: int, width: int) -> list[Op]:
    """``35000FT`` in white, then the climb or descent arrow and rate in its own color."""

    plane = flight.aircraft
    if plane.on_ground:
        return [line(SMALL, baseline, WHITE, "GROUND", width)]
    if plane.altitude_ft is None:
        return []
    altitude = f"{plane.altitude_ft}FT"
    ops: list[Op] = [line(SMALL, baseline, WHITE, altitude, width)]
    rate = plane.vertical_rate_fpm
    if rate is not None and abs(rate) >= LEVEL_FPM:
        x = LEFT + (len(altitude) + 1) * CHAR_WIDTH[SMALL]
        text = fit(f"{UP if rate > 0 else DOWN}{abs(rate)}", SMALL, width - x)
        if text:  # a garbage altitude can leave no room
            ops.append(Text(SMALL, x, baseline, GREEN if rate > 0 else ORANGE, text))
    return ops


def quiet(wall: float, radius_km: float, zone: tzinfo | None = None, width: int = 64) -> list[Op]:
    """No flight in range: the time large with AM or PM beside it, the date, and why."""

    at = _clock(wall, zone)
    time_text, half = _hour_minute(at), f"{at:%p}"
    group = len(time_text) * CHAR_WIDTH[BIG] + 1 + len(half) * CHAR_WIDTH[SMALL]
    x = max(0, (width - group) // 2)
    return [
        Text(BIG, x, 24, WHITE, time_text),
        Text(SMALL, x + len(time_text) * CHAR_WIDTH[BIG] + 1, 24, GREY, half),
        centered(MEDIUM, 38, GREY, f"{at:%a} {at:%b} {at.day}", width),
        centered(SMALL, 50, GREY, "NO FLIGHTS", width),
        centered(SMALL, 58, DIM, f"WITHIN {nautical(radius_km)}", width),
    ]


def offline(age: float | None, error: str | None, wall: float, zone: tzinfo | None = None,
            width: int = 64) -> list[Op]:
    """No live data: how old the last data is (or that there is none), why, and the time.

    The reason drops ``[Errno n]`` and brackets, so ``unreachable ([Errno 61] Connection
    refused)`` reads ``UNREACHABLE / CONNECTION / REFUSED`` (amended D-012).
    """

    ops: list[Op] = [
        centered(MEDIUM, 12, RED, "OFFLINE", width),
        centered(SMALL, 22, WHITE, "NO DATA YET" if age is None else f"DATA {ago(age)} OLD", width),
    ]
    chars = width // CHAR_WIDTH[SMALL]
    reason = " ".join(ERRNO.sub(" ", error or "").replace("(", " ").replace(")", " ").split())
    for row, text in enumerate(textwrap.wrap(panel_text(reason), chars)[:ERROR_LINES]):
        ops.append(centered(SMALL, 33 + row * 7, GREY, text, width))
    at = _clock(wall, zone)
    ops.append(centered(SMALL, 56, GREY, f"{_hour_minute(at)} {at:%p}", width))
    return ops


def connecting(width: int = 64) -> list[Op]:
    return [centered(MEDIUM, 28, CYAN, "FLIGHTS", width), centered(SMALL, 38, GREY, "CONNECTING...", width)]
