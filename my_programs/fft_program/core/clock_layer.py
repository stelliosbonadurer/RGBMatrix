"""The ``clock`` layer type: the time of day, drawn over or under other layers.

It reads nothing from the audio. A layer must name an analyzer, so it takes the
standard one, whose primary projection runs whether or not a layer uses it.

``prepare`` compares the wall-clock second and does nothing more within it. When the
shown text changes it lays the text out once into a list of ``(x, y, r, g, b)``
pixels; ``draw`` only replays that list. Named allocations: the time strings once a
second, and the pixel sets and list once per change of the text (or colon blink).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, tzinfo
import math
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.layer_plan import (
    BRIGHTNESS_DEFAULT,
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    LayerBuildContext,
    LayerPlanCompilationError,
    LayerRuntimeComponents,
    LayerSettingsError,
    LayerType,
    LayerTypeRuntime,
)
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings


CLOCK_LAYER_TYPE = "clock"

TIME_FORMATS = ("12-hour", "24-hour")
# The same zones as the controller's NETWORK_TIME_ZONE (pinned by a test). The Pi's
# own zone is London, so "system" is not the default.
TIME_ZONES = (
    "system",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Phoenix",
    "America/Los_Angeles",
    "America/Anchorage",
    "Pacific/Honolulu",
    "Europe/London",
    "UTC",
)
COLORS: dict[str, tuple[int, int, int]] = {
    "orange": (255, 70, 0),
    "green": (40, 255, 90),
    "blue": (60, 140, 255),
    "red": (255, 20, 20),
    "yellow": (255, 200, 0),
    "lime": (150, 255, 0),
    "cyan": (0, 220, 255),
    "purple": (150, 60, 255),
    "pink": (255, 60, 160),
    "white": (255, 255, 255),
}
SIZES = {"small": 1, "medium": 2, "large": 3}  # panel pixels per glyph pixel
BACKDROPS = ("outline", "box", "none")
HORIZONTALS = ("left", "center", "right")
VERTICALS = ("top", "middle", "bottom")
OFFSET_LIMIT = 63
MARGIN = 1  # from the panel's edge, leaving room for the outline
DATE_GAP = 2
SUFFIX_GAP = 2

# Rows of the 5-high glyphs; '#' is lit.
_GLYPH_ROWS = {
    "0": "### #.# #.# #.# ###", "1": ".#. ##. .#. .#. ###",
    "2": "### ..# ### #.. ###", "3": "### ..# ### ..# ###",
    "4": "#.# #.# ### ..# ..#", "5": "### #.. ### ..# ###",
    "6": "### #.. ### #.# ###", "7": "### ..# ..# ..# ..#",
    "8": "### #.# ### #.# ###", "9": "### #.# ### ..# ###",
    ":": ". # . # .", " ": ". . . . .",
    "A": ".#. #.# ### #.# #.#", "B": "##. #.# ##. #.# ##.",
    "C": ".## #.. #.. #.. .##", "D": "##. #.# #.# #.# ##.",
    "E": "### #.. ##. #.. ###", "F": "### #.. ##. #.. #..",
    "G": ".## #.. #.# #.# .##", "H": "#.# #.# ### #.# #.#",
    "I": "### .#. .#. .#. ###", "J": "..# ..# ..# #.# .#.",
    "L": "#.. #.. #.. #.. ###", "M": "#.# ### ### #.# #.#",
    "N": "#..# ##.# #.## #..# #..#", "O": ".#. #.# #.# #.# .#.",
    "P": "##. #.# ##. #.. #..", "R": "##. #.# ##. #.# #.#",
    "S": ".## #.. .#. ..# ##.", "T": "### .#. .#. .#. .#.",
    "U": "#.# #.# #.# #.# ###", "V": "#.# #.# #.# #.# .#.",
    "W": "#...# #...# #.#.# ##.## #...#", "Y": "#.# #.# .#. .#. .#.",
}
GLYPH_HEIGHT = 5
GLYPHS: dict[str, tuple[int, tuple[tuple[int, int], ...]]] = {
    character: (
        len(rows.split()[0]),
        tuple(
            (x, y)
            for y, row in enumerate(rows.split())
            for x, cell in enumerate(row)
            if cell == "#"
        ),
    )
    for character, rows in _GLYPH_ROWS.items()
}
# English whatever the process locale.
_WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
           "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

_WHEN_12_HOUR = {"field": "time_format", "values": ["12-hour"]}


def clock_settings_descriptor() -> dict[str, object]:
    return {
        "groups": [
            {"id": "time", "label": "Time"},
            {"id": "clock_look", "label": "Look"},
            {"id": "placement", "label": "Placement"},
        ],
        "fields": [
            {"name": "time_format", "label": "Format", "group": "time",
             "type": "choice", "choices": list(TIME_FORMATS), "default": "12-hour",
             "help": "12-hour shows 9:41, 24-hour shows 21:41."},
            {"name": "show_am_pm", "label": "AM/PM", "group": "time",
             "type": "boolean", "default": True, "shown_when": _WHEN_12_HOUR,
             "help": "Small AM or PM after the time."},
            {"name": "show_seconds", "label": "Seconds", "group": "time",
             "type": "boolean", "default": False,
             "help": "Adds the seconds. The large size doesn't fit with them, so it draws as medium."},
            {"name": "blink_colon", "label": "Blinking colon", "group": "time",
             "type": "boolean", "default": False,
             "help": "The colon is off every other second."},
            {"name": "show_date", "label": "Date", "group": "time",
             "type": "boolean", "default": False,
             "help": "A small line under the time, such as TUE DEC 29."},
            {"name": "time_zone", "label": "Time zone", "group": "time",
             "type": "choice", "choices": list(TIME_ZONES), "default": "America/Denver",
             "help": "\"system\" uses the Pi's own time zone."},
            {"name": "size", "label": "Size", "group": "clock_look",
             "type": "choice", "choices": list(SIZES), "default": "medium",
             "help": "Digits 5, 10, or 15 pixels high."},
            {"name": "color", "label": "Color", "group": "clock_look",
             "type": "choice", "choices": list(COLORS), "default": "white",
             "help": "Color of the time and the date."},
            {"name": "brightness", "label": "Layer brightness", "group": "clock_look",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Scales the clock's color. The panel's LED brightness still applies on top."},
            {"name": "backdrop", "label": "Backdrop", "group": "clock_look",
             "type": "choice", "choices": list(BACKDROPS), "default": "outline",
             "help": "What keeps the clock readable over the layers below it: a black outline, a black box, or nothing."},
            {"name": "horizontal", "label": "Across", "group": "placement",
             "type": "choice", "choices": list(HORIZONTALS), "default": "center",
             "help": "Where the clock sits from left to right."},
            {"name": "vertical", "label": "Up and down", "group": "placement",
             "type": "choice", "choices": list(VERTICALS), "default": "top",
             "help": "Where the clock sits from top to bottom."},
            {"name": "offset_x", "label": "Nudge right (pixels)", "group": "placement",
             "type": "integer", "min": -OFFSET_LIMIT, "max": OFFSET_LIMIT, "default": 0,
             "help": "Moves the clock from that place. Negative moves it left. Pixels past the edge are cut off."},
            {"name": "offset_y", "label": "Nudge down (pixels)", "group": "placement",
             "type": "integer", "min": -OFFSET_LIMIT, "max": OFFSET_LIMIT, "default": 0,
             "help": "Moves the clock from that place. Negative moves it up. Pixels past the edge are cut off."},
        ],
    }


_FIELDS: tuple[Mapping[str, Any], ...] = tuple(clock_settings_descriptor()["fields"])  # type: ignore[arg-type]
CLOCK_SETTING_NAMES = frozenset(field["name"] for field in _FIELDS)


def normalize_clock_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    """Validate one complete clock settings object against the descriptor."""

    del output_backend  # the type lists only direct
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    missing = CLOCK_SETTING_NAMES - set(value)
    extra = set(value) - CLOCK_SETTING_NAMES
    if missing or extra:
        detail = []
        if missing:
            detail.append(f"missing {sorted(missing)!r}")
        if extra:
            detail.append(f"unknown {sorted(extra, key=str)!r}")
        raise LayerSettingsError("settings fields are invalid: " + "; ".join(detail))

    normalized: dict[str, object] = {}
    for field in _FIELDS:
        name, kind = field["name"], field["type"]
        item: Any = value[name]
        if kind == "choice":
            if not isinstance(item, str) or item not in field["choices"]:
                raise LayerSettingsError(
                    f"{name} must be one of " + ", ".join(field["choices"]), field=name
                )
        elif kind == "boolean":
            if not isinstance(item, bool):
                raise LayerSettingsError(f"{name} must be true or false", field=name)
        else:
            integer = kind == "integer"
            low, high = field["min"], field["max"]
            if (
                isinstance(item, bool)
                or not isinstance(item, int if integer else (int, float))
                or not low <= item <= high  # also refuses NaN
            ):
                raise LayerSettingsError(
                    f"{name} must be {'an integer' if integer else 'a number'} "
                    f"between {low:g} and {high:g}",
                    field=name,
                )
            item = int(item) if integer else float(item)
        normalized[name] = item
    return normalized


def text_width(text: str, scale: int) -> int:
    """Panel columns of ``text``, with one glyph pixel between characters."""
    return scale * (sum(GLYPHS[character][0] + 1 for character in text) - 1)


class ClockPresentation:
    """One clock layer's settings and the pixels of the text it last laid out."""

    __slots__ = (
        "pixels", "_backdrop", "_blink", "_color", "_date", "_height", "_horizontal",
        "_now", "_offset", "_scale", "_second", "_seconds", "_shown", "_suffix",
        "_twelve", "_vertical", "_width", "_zone",
    )

    def __init__(
        self,
        settings: Mapping[str, Any],
        *,
        width: int = 64,
        height: int = 64,
        zone: tzinfo | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._width, self._height = width, height
        self._zone, self._now = zone, now
        self._twelve = settings["time_format"] == "12-hour"
        self._suffix = self._twelve and settings["show_am_pm"]
        self._seconds = settings["show_seconds"]
        self._blink = settings["blink_colon"]
        self._date = settings["show_date"]
        self._backdrop = settings["backdrop"]
        self._horizontal = settings["horizontal"]
        self._vertical = settings["vertical"]
        self._offset = (settings["offset_x"], settings["offset_y"])
        brightness = settings["brightness"]
        self._color = tuple(round(part * brightness) for part in COLORS[settings["color"]])
        # Chosen from the widest time, so the size never changes with the hour.
        widest = "00:00:00" if self._seconds else "00:00"
        suffix_width = SUFFIX_GAP + text_width("AM", 1) if self._suffix else 0
        self._scale = SIZES[settings["size"]]
        while self._scale > 1 and text_width(widest, self._scale) + suffix_width > width:
            self._scale -= 1
        self._second: int | None = None
        self._shown: tuple[str, str, str, bool] | None = None
        self.pixels: list[tuple[int, int, int, int, int]] = []

    def prepare(self, _result: Any) -> None:
        second = math.floor(self._now())
        if second == self._second:
            return
        self._second = second
        at = datetime.fromtimestamp(second, self._zone)
        hour = str(at.hour % 12 or 12) if self._twelve else f"{at.hour:02d}"
        text = f"{hour}:{at.minute:02d}"
        if self._seconds:
            text += f":{at.second:02d}"
        shown = (
            text,
            ("AM" if at.hour < 12 else "PM") if self._suffix else "",
            f"{_WEEKDAYS[at.weekday()]} {_MONTHS[at.month - 1]} {at.day}" if self._date else "",
            not self._blink or at.second % 2 == 0,
        )
        if shown != self._shown:
            self._shown = shown
            self.pixels = self._lay_out(*shown)

    def _lay_out(
        self, text: str, suffix: str, date: str, colon: bool
    ) -> list[tuple[int, int, int, int, int]]:
        scale = self._scale
        time_width = text_width(text, scale)
        line_width = time_width + (SUFFIX_GAP + text_width(suffix, 1) if suffix else 0)
        time_height = GLYPH_HEIGHT * scale
        date_width = text_width(date, 1) if date else 0
        block_width = max(line_width, date_width)
        block_height = time_height + (DATE_GAP + GLYPH_HEIGHT if date else 0)
        left = _place(self._horizontal, HORIZONTALS, self._width, block_width) + self._offset[0]
        top = _place(self._vertical, VERTICALS, self._height, block_height) + self._offset[1]

        def indent(line: int) -> int:
            # A shorter line sits on the block's own side.
            return _align(self._horizontal, HORIZONTALS, block_width - line)

        lit: set[tuple[int, int]] = set()
        x = left + indent(line_width)
        _add_text(lit, text, x, top, scale, colon)
        if suffix:
            _add_text(lit, suffix, x + time_width + SUFFIX_GAP,
                      top + time_height - GLYPH_HEIGHT, 1, True)
        if date:
            _add_text(lit, date, left + indent(date_width),
                      top + time_height + DATE_GAP, 1, True)

        if self._backdrop == "outline":
            dark = {
                (x + dx, y + dy)
                for x, y in lit for dx in (-1, 0, 1) for dy in (-1, 0, 1)
            } - lit
        elif self._backdrop == "box":
            dark = {
                (x, y)
                for x in range(left - 1, left + block_width + 1)
                for y in range(top - 1, top + block_height + 1)
            } - lit
        else:
            dark = set()
        width, height = self._width, self._height
        return [
            (x, y, *color)
            for cells, color in ((dark, (0, 0, 0)), (lit, self._color))
            for x, y in cells
            if 0 <= x < width and 0 <= y < height
        ]

    def draw(self, canvas: Any) -> None:
        set_pixel = canvas.SetPixel
        for x, y, red, green, blue in self.pixels:
            set_pixel(x, y, red, green, blue)


def _align(choice: str, choices: tuple[str, ...], spare: int) -> int:
    """The start of something with ``spare`` room: at the start, middle, or end."""
    return (0, spare // 2, spare)[choices.index(choice)]


def _place(choice: str, choices: tuple[str, ...], room: int, length: int) -> int:
    margin = max(0, min(MARGIN, (room - length) // 2))
    return margin + _align(choice, choices, room - length - 2 * margin)


def _add_text(
    lit: set[tuple[int, int]], text: str, x: int, y: int, scale: int, colon: bool
) -> None:
    for character in text:
        glyph_width, cells = GLYPHS[character]
        if colon or character != ":":
            for cell_x, cell_y in cells:
                for dx in range(scale):
                    for dy in range(scale):
                        lit.add((x + cell_x * scale + dx, y + cell_y * scale + dy))
        x += (glyph_width + 1) * scale


def _build_clock(context: LayerBuildContext) -> LayerTypeRuntime:
    registry = context.analyzer_registry
    width, height = context.width, context.height

    def factory(definition, _analyzer, output_backend):
        settings = normalize_clock_settings(
            thaw_settings(definition.settings), output_backend
        )
        name = str(settings["time_zone"])
        try:
            zone = None if name == "system" else ZoneInfo(name)
        except (KeyError, OSError) as exc:  # no time zone data on this system
            raise LayerPlanCompilationError(
                f"time zone {name!r} is not available here", layer_id=definition.layer_id
            ) from exc
        presentation = ClockPresentation(settings, width=width, height=height, zone=zone)
        return LayerRuntimeComponents(
            presentation_state=presentation,
            prepare=presentation.prepare,
            draw=presentation.draw,
            smoothed_bars=None,
        )

    return LayerTypeRuntime(
        factory=factory,
        resolve_analyzer=lambda definition: registry.resolve(definition.analyzer),
    )


CLOCK = LayerType(
    layer_type=CLOCK_LAYER_TYPE,
    label="Clock",
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=clock_settings_descriptor,
    normalize=normalize_clock_settings,
    build=_build_clock,
)


def default_clock_settings() -> dict[str, object]:
    return {field["name"]: field["default"] for field in _FIELDS}


__all__ = [
    "CLOCK",
    "CLOCK_LAYER_TYPE",
    "CLOCK_SETTING_NAMES",
    "ClockPresentation",
    "GLYPHS",
    "TIME_ZONES",
    "clock_settings_descriptor",
    "default_clock_settings",
    "normalize_clock_settings",
    "text_width",
]
