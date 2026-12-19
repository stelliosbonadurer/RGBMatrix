"""What the panel shows, as drawing operations (no rgbmatrix import).

Three screens: home (the count), the strobe that announces a join, and the
info card that follows it (D-006). Each function returns a list of operations
that ``main.draw`` replays on the canvas, so tests can check them on the Mac.
Text uses the upstream BDF fonts: ``small`` 4x6 (16 characters a line) and
``big`` 10x20.
"""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata
from typing import Sequence, Union

SMALL, BIG = "small", "big"
CHAR_WIDTH = {SMALL: 4, BIG: 10}
SMALL_LINE = 7
STROBE_PERIOD = 0.2  # one red and one white flash: 5 per second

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
BLACK: Color = (0, 0, 0)

KIND_COLORS = {"self": BLUE, "router": GREEN}


@dataclass(frozen=True)
class Text:
    font: str
    x: int
    baseline: int
    color: Color
    text: str


@dataclass(frozen=True)
class Fill:
    color: Color


@dataclass(frozen=True)
class Rect:
    x0: int
    y0: int
    x1: int  # inclusive
    y1: int
    color: Color


Op = Union[Text, Fill, Rect]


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


def strobe(device: dict, elapsed: float, width: int = 64) -> list[Op]:
    """The aggressive part: the whole panel flashes, saying iPhone, new, or back."""

    red_phase = (elapsed % STROBE_PERIOD) < STROBE_PERIOD / 2
    ops: list[Op] = [Fill(RED if red_phase else WHITE)]
    ink = WHITE if red_phase else RED
    back = device.get("away") is not None
    if device.get("test"):
        words = "TEST", "ALERT"
    elif device.get("iphone"):
        words = "IPHONE", "IS BACK" if back else "FIRST VISIT"
    else:
        words = ("BACK" if back else "NEW"), "DEVICE"
    ops.append(centered(words[0], BIG, 30, ink, width))
    ops.append(centered(words[1], SMALL, 42, ink, width))
    return ops


def card(device: dict, count: int, remaining: float, hold: float,
         now: float, width: int = 64) -> list[Op]:
    """Who joined: name, IP, MAC, type, how long it was away, and the new count."""

    ops: list[Op] = []
    # A slow red border pulse keeps the card noticeable after the strobe.
    if int(now * 2) % 2 == 0:
        ops += [Rect(0, 0, width - 1, 0, RED), Rect(0, 0, 0, 63, RED),
                Rect(width - 1, 0, width - 1, 63, RED), Rect(0, 63, width - 1, 63, RED)]
    away = device.get("away")
    if device.get("test"):
        title = "TEST ALERT"
    elif device.get("iphone"):
        title = "IPHONE IS BACK" if away is not None else "NEW IPHONE"
    else:
        title = "DEVICE IS BACK" if away is not None else "NEW DEVICE"
    ops.append(centered(title, SMALL, 7, YELLOW, width))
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
        ops.append(Text(SMALL, 2, 51, YELLOW, gone))
    ops.append(Text(SMALL, 2, 58, WHITE, fit(f"NOW {count} DEVICES", SMALL, width - 2)))
    # The time left on the card, shrinking.
    bar = int((width - 4) * max(0.0, min(1.0, remaining / hold))) if hold > 0 else 0
    if bar > 0:
        ops.append(Rect(2, 61, 1 + bar, 61, YELLOW))
    return ops
