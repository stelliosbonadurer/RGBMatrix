"""What the panel shows, as drawing operations (no rgbmatrix import).

Two screens: home (the count), and the info card for an arrival, whose border
breathes softly at first (D-006, D-012). Each function returns a list of operations
that ``main.draw`` replays on the canvas, so tests can check them on the Mac.
Text uses the upstream BDF fonts: ``small`` 4x6 (16 characters a line) and
``big`` 10x20.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import unicodedata
from typing import Sequence, Union

SMALL, BIG = "small", "big"
CHAR_WIDTH = {SMALL: 4, BIG: 10}
SMALL_LINE = 7
BREATH_PERIOD = 2.5  # seconds for the border to brighten and fade once

Color = tuple[int, int, int]

CYAN: Color = (70, 200, 255)
WHITE: Color = (255, 255, 255)
GREY: Color = (110, 110, 110)
DIM: Color = (45, 45, 45)
YELLOW: Color = (255, 210, 40)
GREEN: Color = (60, 230, 90)
RED: Color = (255, 0, 0)
PINK: Color = (230, 90, 220)
ORANGE: Color = (255, 140, 30)
BLUE: Color = (60, 110, 255)
SOFT_BLUE: Color = (25, 90, 150)

KIND_COLORS = {"self": BLUE, "router": GREEN}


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


def device_color(device: dict) -> Color:
    color = KIND_COLORS.get(device.get("kind"), PINK if device.get("private") else ORANGE)
    return color if device.get("present", True) else tuple(c // 4 for c in color)


def home(view: dict, now: float, width: int = 64, height: int = 64) -> list[Op]:
    """The count, a dot per device, the latest event, and the subnet."""

    ops: list[Op] = [Text(SMALL, 1, 6, CYAN, "NETWORK")]
    if view.get("scanning") and int(now * 4) % 2 == 0:
        ops.append(Rect(width - 3, 1, width - 2, 2, GREEN))
    error = view.get("error")
    if error and not view.get("devices"):
        ops.append(centered("NO", BIG, 30, RED, width))
        ops.append(centered("NETWORK", SMALL, 41, WHITE, width))
        ops.append(centered(fit(str(error).upper()), SMALL, 63, GREY, width))
        return ops
    devices: Sequence[dict] = view.get("devices") or []
    if not devices and view.get("scans", 0) == 0:
        ops.append(centered("..", BIG, 30, GREY, width))
        ops.append(centered("SCANNING", SMALL, 41, WHITE, width))
    else:
        count = len(devices)
        ops.append(centered(str(count), BIG, 30, YELLOW, width))
        ops.append(centered("DEVICE" if count == 1 else "DEVICES", SMALL, 41, WHITE, width))
    # One 2x2 dot per device on a 4-pixel pitch: 16 a row, two rows.
    per_row = max(1, (width - 2) // 4)
    for index, device in enumerate(devices[: per_row * 2]):
        x = 1 + (index % per_row) * 4 + (width - 2 - per_row * 4) // 2 + 1
        y = 45 + (index // per_row) * 4
        ops.append(Rect(x, y, x + 1, y + 1, device_color(device)))
    status = status_line(view, now)
    if status:
        ops.append(Text(SMALL, 1, 57, status[1], fit(status[0], SMALL, width - 1)))
    if view.get("network"):
        ops.append(centered(view["network"], SMALL, 63, GREY, width))
    return ops


def status_line(view: dict, now: float) -> tuple[str, Color] | None:
    if view.get("warming_up"):
        return "LEARNING...", GREY
    events = view.get("events") or []
    if not events:
        return None
    event = events[-1]
    sign, color = ("+", GREEN) if event["kind"] == "joined" else ("-", RED)
    label = panel_text(event.get("name") or "") or "*." + event["ip"].rsplit(".", 1)[-1]
    when = ago(now - event["at"])
    room = 15 - len(when) - 2  # sign, space; the line starts at x=1
    return f"{sign}{label[:room]} {when}", color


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
