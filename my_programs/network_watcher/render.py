"""What the panel shows, as drawing operations (no rgbmatrix import).

Two screens: home (the network now and its last change), and the info card for an arrival, whose border
breathes softly at first (D-006, D-012). Each function returns a list of operations
that ``main.draw`` replays on the canvas, so tests can check them on the Mac.
Text uses the upstream BDF fonts: ``small`` 4x6 (16 characters a line),
``medium`` 5x8, and ``big`` 10x20.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
import math
import unicodedata
from typing import Sequence, Union

from .identity import UNKNOWN

SMALL, MEDIUM, BIG = "small", "medium", "big"
CHAR_WIDTH = {SMALL: 4, MEDIUM: 5, BIG: 10}
SMALL_LINE = 7
SPIN_PERIOD = 1.2  # seconds for the scan dots to go around once
# Eight dots clockwise around a 7x7 ring, and the brightness of the lit one and its tail.
SPIN_RING = ((3, 0), (5, 1), (6, 3), (5, 5), (3, 6), (1, 5), (0, 3), (1, 1))
SPIN_TAIL = (1.0, 0.5, 0.25, 0.1)
FRESH_SECONDS = 300  # a change keeps its color this long, then it is history (D-018)
BREATH_PERIOD = 2.5  # seconds for the border to brighten and fade once

Color = tuple[int, int, int]

CYAN: Color = (70, 200, 255)
BLACK: Color = (0, 0, 0)
WHITE: Color = (255, 255, 255)
GREY: Color = (110, 110, 110)
DIM: Color = (45, 45, 45)
YELLOW: Color = (255, 210, 40)
GREEN: Color = (60, 230, 90)
RED: Color = (255, 0, 0)
PINK: Color = (230, 90, 220)
ORANGE: Color = (255, 140, 30)
SOFT_BLUE: Color = (25, 90, 150)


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
    """The fonts draw ASCII: a curly apostrophe or an accent becomes the plain one."""

    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def fit(text: str, font: str = SMALL, width: int = 64) -> str:
    return text[: max(0, width // CHAR_WIDTH[font])]


def centered(text: str, font: str, baseline: int, color: Color, width: int = 64) -> Text:
    text = fit(text, font, width)
    return Text(font, max(0, (width - len(text) * CHAR_WIDTH[font]) // 2), baseline, color, text)


def compact_mac(mac: str) -> str:
    """``e0:85:4d:08:c9:0e`` -> ``E0854D-08C90E`` (13 characters, fits a line)."""

    digits = mac.replace(":", "").upper()
    return f"{digits[:6]}-{digits[6:]}" if len(digits) == 12 else digits


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def wrap(text: str, width_chars: int, lines: int) -> list[str]:
    """Hard-wrap a name into at most ``lines`` lines."""

    text = text.strip()
    return [text[i:i + width_chars] for i in range(0, len(text), width_chars)][:lines] or [""]


def clock_time(at: float, now: float, zone: tzinfo | None = None) -> str:
    """``3:42 PM`` today, ``THU 3:42 PM`` this week, else ``DEC 10``. No zone: the Pi's own."""

    then, today = datetime.fromtimestamp(at, zone), datetime.fromtimestamp(now, zone)
    days = (today.date() - then.date()).days
    if days >= 7:
        return f"{then:%b} {then.day}".upper()
    time = f"{then.hour % 12 or 12}:{then:%M %p}"
    return time if days <= 0 else f"{then:%a} {time}".upper()


def spinner(now: float, x: int, y: int) -> list[Op]:
    """Dots chasing around a ring whose top left is ``x, y``: a scan is running (D-015)."""

    head = int(now / SPIN_PERIOD * len(SPIN_RING)) % len(SPIN_RING)
    ops: list[Op] = []
    for behind, level in enumerate(SPIN_TAIL):
        dx, dy = SPIN_RING[(head - behind) % len(SPIN_RING)]
        color = tuple(round(c * level) for c in CYAN)
        ops.append(Rect(x + dx, y + dy, x + dx, y + dy, color))
    return ops


def badge(count: int | None, width: int = 64, height: int = 64) -> list[Op]:
    """The device count in the bottom right corner, over another program: scanning is
    on (D-017). Dots until the first scan ends. Black behind it keeps it readable."""

    text = ".." if count is None else str(count)
    left = width - len(text) * CHAR_WIDTH[SMALL]
    return [Rect(left - 1, height - 7, width - 1, height - 1, BLACK),
            Text(SMALL, left, height - 1, YELLOW, text)]


def home(view: dict, now: float, width: int = 64, height: int = 64,
         zone: tzinfo | None = None) -> list[Op]:
    """Top to bottom: the network's name, how many devices, the time, and the last
    change: what type of device, whether it came or went, and when (D-014). An old
    change is grey and says how long ago, so it can't pass for who is here now (D-018).
    Dots spin in the bottom right corner during a scan."""

    ops: list[Op] = []
    title = panel_text(view.get("ssid") or "") or view.get("network") or "NETWORK"
    ops.append(centered(title, SMALL, 6, CYAN, width))
    devices: Sequence[dict] = view.get("devices") or []
    error = view.get("error")
    if error and not devices:
        ops.append(centered("NO", BIG, 30, RED, width))
        ops.append(centered("NETWORK", SMALL, 39, WHITE, width))
        ops.append(centered(str(error).upper(), SMALL, 62, GREY, width))
        return ops
    if view.get("scanning"):
        ops += spinner(now, width - 7, height - 7)
    scanned = bool(devices) or view.get("scans", 0) > 0
    count = view.get("count", len(devices))
    ops.append(centered(str(count) if scanned else "..", BIG, 21, YELLOW if scanned else GREY, width))
    label = "SCANNING" if not scanned else "DEVICE" if count == 1 else "DEVICES"
    ops.append(centered(label, SMALL, 28, WHITE, width))
    ops.append(centered(clock_time(now, now, zone), MEDIUM, 38, WHITE, width))
    change = view.get("last_change")
    if change:
        kind = change["type"] if change["type"] != UNKNOWN else change.get("name") or change["ip"]
        joined = change["kind"] == "joined"
        age = now - change["at"]
        color = GREY if age >= FRESH_SECONDS else GREEN if joined else ORANGE
        when = "JUST NOW" if age < 60 else f"{ago(age).upper()} AGO"
        ops.append(centered(panel_text(kind) or change["ip"], SMALL, 48, color, width))
        ops.append(centered(f"{'JOINED' if joined else 'LEFT'} {when}", SMALL, 55, color, width))
        ops.append(centered(clock_time(change["at"], now, zone), SMALL, 62, GREY, width))
    elif scanned:
        ops.append(centered("LEARNING..." if view.get("warming_up") else "NO CHANGES YET",
                            SMALL, 55, GREY, width))
    return ops


def breath(elapsed: float) -> Color:
    """The border's color: from black up to a soft blue and back, slowly (D-012)."""

    level = (1 - math.cos(2 * math.pi * elapsed / BREATH_PERIOD)) / 2
    return tuple(round(c * level) for c in SOFT_BLUE)


def card(device: dict, count: int, remaining: float, hold: float,
         pulse: float | None = None, width: int = 64) -> list[Op]:
    """With a breathing border while ``pulse`` counts its seconds. Who joined: name, IP, MAC, type, how long it was away, and the new count."""

    ops: list[Op] = []
    if pulse is not None:
        color = breath(pulse)
        ops += [Rect(0, 0, width - 1, 0, color), Rect(0, 0, 0, 63, color),
                Rect(width - 1, 0, width - 1, 63, color), Rect(0, 63, width - 1, 63, color)]
    away = device.get("away")
    if device.get("test"):
        title = "TEST ALERT"
    elif device.get("iphone"):
        title = "IPHONE IS BACK" if away is not None else "NEW IPHONE"
    else:
        title = "DEVICE IS BACK" if away is not None else "NEW DEVICE"
    ops.append(centered(title, SMALL, 7, CYAN, width))
    name = panel_text(device.get("name") or "") or "unknown"
    for row, line in enumerate(wrap(name, 15, 2)):
        ops.append(Text(SMALL, 2, 15 + row * SMALL_LINE, WHITE if device.get("name") else GREY, line))
    ops.append(Text(SMALL, 2, 30, CYAN, fit(device.get("ip", ""), SMALL, width - 2)))
    ops.append(Text(SMALL, 2, 37, GREEN, compact_mac(device.get("mac", ""))))
    kind = panel_text(device.get("type") or "Unknown").upper()
    ops.append(Text(SMALL, 2, 44, PINK, fit(kind, SMALL, width - 3)))
    if not device.get("test"):
        # How long, not when: the Pi's clock may be set to another time zone.
        gone = "FIRST VISIT" if away is None else f"AWAY {ago(away).upper()}"
        ops.append(Text(SMALL, 2, 51, WHITE, gone))
    ops.append(Text(SMALL, 2, 58, WHITE, fit(f"NOW {count} DEVICES", SMALL, width - 2)))
    # The time left on the card, shrinking.
    bar = int((width - 4) * max(0.0, min(1.0, remaining / hold))) if hold > 0 else 0
    if bar > 0:
        ops.append(Rect(2, 61, 1 + bar, 61, DIM))
    return ops
