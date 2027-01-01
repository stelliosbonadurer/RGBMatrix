"""The ``album-art`` layer type: the cover of the song that is playing.

``core/song_finder.py`` names the song from the sound already being captured, only while
a layer of this type is visible. This module turns its cover into one Pillow image when
the cover changes; ``draw`` uploads that image with a single ``SetImage`` call, as 4,096
``SetPixel`` calls would cost far more. Named allocations: that image, once per cover.
Per frame ``prepare`` reads a clock and compares two references.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

try:
    from PIL import Image
except ModuleNotFoundError:  # the browser demo has none, and never finds a cover
    Image = None  # type: ignore[assignment]

from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.layer_plan import (
    BRIGHTNESS_DEFAULT,
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    LayerBuildContext,
    LayerRuntimeComponents,
    LayerSettingsError,
    LayerType,
    LayerTypeRuntime,
)
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings
from core.song_finder import COVER_SIZE, LISTENING, NOT_ALLOWED, UNAVAILABLE, finder_for


ALBUM_ART_LAYER_TYPE = "album-art"

SIZES = {"full": 64, "large": 48, "medium": 32, "small": 24}
HORIZONTALS = ("left", "center", "right")
VERTICALS = ("top", "middle", "bottom")
_WHEN_NEW_ONLY = {"field": "new_only", "values": [True]}
NEW_SECONDS_MIN, NEW_SECONDS_MAX, NEW_SECONDS_DEFAULT = 1.0, 300.0, 10.0
_PLACED = {"field": "size", "values": ["large", "medium", "small"]}

# An eighth note, 5x8, and the slash over it when no song can be looked up.
_NOTE = tuple(
    (x, y)
    for y, row in enumerate("..#.. ..##. ..#.# ..#.. ..#.. ###.. ###.. .#...".split())
    for x, cell in enumerate(row)
    if cell == "#"
)
_NOTE_SIZE = (5, 8)
_NOTE_COLOR = (70, 70, 70)
_SLASH = tuple((x, 7 - x) for x in range(-1, 7))
_SLASH_COLOR = (150, 0, 0)


def album_art_settings_descriptor() -> dict[str, object]:
    return {
        "groups": [
            {"id": "cover_look", "label": "Look"},
            {"id": "cover_placement", "label": "Placement"},
        ],
        "fields": [
            {"name": "size", "label": "Size", "group": "cover_look",
             "type": "choice", "choices": list(SIZES), "default": "full",
             "help": "The cover is 64, 48, 32, or 24 pixels wide. It hides the layers below it, so put a full one at the bottom. It needs Song recognition, a switch under Analyzer: while this layer shows, the Pi sends a fingerprint of the sound (not a recording) to Shazam about once a minute."},
            {"name": "brightness", "label": "Layer brightness", "group": "cover_look",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Dims the cover, so bars over it stand out. The panel's LED brightness still applies on top."},
            {"name": "new_only", "label": "Only show new albums", "group": "cover_look",
             "type": "boolean", "default": False,
             "help": "The cover shows for a while when a different album is found, then clears. Another song from the same album doesn't bring it back."},
            {"name": "new_seconds", "label": "Show for (s)", "group": "cover_look",
             "type": "number", "min": NEW_SECONDS_MIN, "max": NEW_SECONDS_MAX,
             "default": NEW_SECONDS_DEFAULT, "shown_when": _WHEN_NEW_ONLY,
             "help": "Seconds a new album's cover stays, from when it is found."},
            {"name": "show_listening", "label": "Listening note", "group": "cover_look",
             "type": "boolean", "default": True,
             "help": "A small gray note while no song is found. A red slash through it means Song recognition is off, or ShazamIO isn't installed on the Pi."},
            {"name": "horizontal", "label": "Across", "group": "cover_placement",
             "type": "choice", "choices": list(HORIZONTALS), "default": "center",
             "shown_when": _PLACED,
             "help": "Where the cover sits from left to right."},
            {"name": "vertical", "label": "Up and down", "group": "cover_placement",
             "type": "choice", "choices": list(VERTICALS), "default": "middle",
             "shown_when": _PLACED,
             "help": "Where the cover sits from top to bottom."},
        ],
    }


_FIELDS: tuple[Mapping[str, Any], ...] = tuple(
    album_art_settings_descriptor()["fields"]  # type: ignore[arg-type]
)
ALBUM_ART_SETTING_NAMES = frozenset(field["name"] for field in _FIELDS)


def normalize_album_art_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    """Validate one complete album-art settings object against the descriptor."""

    del output_backend  # the type lists only direct
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    missing = ALBUM_ART_SETTING_NAMES - set(value)
    extra = set(value) - ALBUM_ART_SETTING_NAMES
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
            low, high = field["min"], field["max"]
            if (
                isinstance(item, bool)
                or not isinstance(item, (int, float))
                or not low <= item <= high  # also refuses NaN
            ):
                raise LayerSettingsError(
                    f"{name} must be a number between {low:g} and {high:g}", field=name
                )
            item = float(item)
        normalized[name] = item
    return normalized


class AlbumArtPresentation:
    """One album-art layer's settings and the image of the cover it last showed."""

    __slots__ = ("_brightness", "_cover", "_finder", "_image", "_note", "_note_at",
                 "_place", "_seconds", "_size", "_time_up")

    def __init__(
        self, settings: Mapping[str, Any], finder: Any, *, width: int = 64, height: int = 64
    ) -> None:
        self._finder = finder
        self._brightness = settings["brightness"]
        self._note = settings["show_listening"]
        self._seconds = settings["new_seconds"] if settings["new_only"] else None
        self._time_up = False
        size = self._size = min(SIZES[settings["size"]], width, height)
        column = HORIZONTALS.index(settings["horizontal"])
        row = VERTICALS.index(settings["vertical"])
        left, top = (width - size) * column // 2, (height - size) * row // 2
        self._place = (left, top)
        self._note_at = (left + (size - _NOTE_SIZE[0]) // 2, top + (size - _NOTE_SIZE[1]) // 2)
        self._cover: Any = None
        self._image: Any = None

    def prepare(self, _result: Any) -> None:
        finder = self._finder
        now = finder.want()
        cover = finder.cover
        if cover is not self._cover:
            self._cover = cover
            self._image = self._render(cover)
        if self._seconds is not None and cover is not None:
            self._time_up = now - cover.album_at >= self._seconds

    def _render(self, cover: Any) -> Any:
        if cover is None or cover.rgb is None or Image is None:
            return None
        image = Image.frombytes("RGB", (COVER_SIZE, COVER_SIZE), cover.rgb)
        if self._size != COVER_SIZE:
            image = image.resize((self._size, self._size), Image.LANCZOS)
        if self._brightness != 1.0:
            image = image.point([round(level * self._brightness) for level in range(256)] * 3)
        return image

    def draw(self, canvas: Any) -> None:
        image = self._image
        if image is not None:
            if not self._time_up:
                canvas.SetImage(image, *self._place)
        elif self._note:
            state = self._finder.state
            blocked = state == UNAVAILABLE or state == NOT_ALLOWED
            if blocked or state == LISTENING:
                left, top = self._note_at
                for x, y in _NOTE:
                    canvas.SetPixel(left + x, top + y, *_NOTE_COLOR)
                if blocked:
                    for x, y in _SLASH:
                        canvas.SetPixel(left + x, top + y, *_SLASH_COLOR)


def _build_album_art(context: LayerBuildContext) -> LayerTypeRuntime:
    registry = context.analyzer_registry
    width, height = context.width, context.height

    def factory(definition, analyzer, output_backend):
        settings = normalize_album_art_settings(
            thaw_settings(definition.settings), output_backend
        )
        presentation = AlbumArtPresentation(
            settings, finder_for(analyzer), width=width, height=height
        )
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


ALBUM_ART = LayerType(
    layer_type=ALBUM_ART_LAYER_TYPE,
    label="Album Art",
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=album_art_settings_descriptor,
    normalize=normalize_album_art_settings,
    build=_build_album_art,
)


def default_album_art_settings() -> dict[str, object]:
    return {field["name"]: field["default"] for field in _FIELDS}


__all__ = [
    "ALBUM_ART",
    "ALBUM_ART_LAYER_TYPE",
    "ALBUM_ART_SETTING_NAMES",
    "AlbumArtPresentation",
    "SIZES",
    "album_art_settings_descriptor",
    "default_album_art_settings",
    "normalize_album_art_settings",
]
