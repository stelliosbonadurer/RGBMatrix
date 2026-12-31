"""The display's shared colors: their settings, and what one plan keeps of them (ADR-0015).

They sit beside the layers in the structure document, as ``colors``. A layer joins by
choosing one of the parts in ``themes/parts.py`` as its theme. A theme rotation has the
same settings here as inside one layer, so their fields and checks are here for both.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from core.setting_checks import LayerSettingsError, exact_fields, number_setting
from themes import get_theme, list_themes
from themes.album import AlbumTheme
from themes.base import BaseTheme
from themes.gradients import DynamicLateralGradientTheme
from themes.notes import NotesTheme
from themes.parts import (
    ACCENT, MAIN, NEIGHBORS, PART_NAMES, SCHEMES, SUPPORT, AccentPart, PartSource, SupportPart,
)
from themes.rotation import BY_TIME, ROTATION_CHANGES, RotatingTheme, Rotation

# Theme rotation: the Theme first, then up to this many others, and again.
MAX_ROTATION_THEMES = 8
ROTATION_SECONDS_MIN, ROTATION_SECONDS_MAX, ROTATION_SECONDS_DEFAULT = 5.0, 3600.0, 60.0
ROTATION_FADE_SECONDS_MAX, ROTATION_FADE_SECONDS_DEFAULT = 10.0, 2.0
ROTATION_DEFAULTS: dict[str, object] = {
    "rotation_enabled": False,
    "rotation_themes": [],
    "rotation_change": BY_TIME,
    "rotation_seconds": ROTATION_SECONDS_DEFAULT,
    "rotation_fade_seconds": ROTATION_FADE_SECONDS_DEFAULT,
}
_WHEN_ROTATION = {"field": "rotation_enabled", "values": [True]}


def rotation_fields(help_text: str) -> list[dict[str, object]]:
    """The descriptor of a rotation's settings; ``help_text`` explains its switch."""

    return [
        {"name": "rotation_enabled", "label": "Rotate themes",
         "type": "boolean", "default": False, "help": help_text},
        # Its choices are the Theme field's, not sent twice, as for particle_theme.
        {"name": "rotation_themes", "label": "Then these themes",
         "shown_when": dict(_WHEN_ROTATION),
         "type": "themes", "max_items": MAX_ROTATION_THEMES, "default": [],
         "help": f"Up to {MAX_ROTATION_THEMES} themes that follow, in this order. With none, the Theme stays."},
        {"name": "rotation_change", "label": "Change",
         "shown_when": dict(_WHEN_ROTATION),
         "type": "choice", "choices": list(ROTATION_CHANGES), "default": BY_TIME,
         "choice_labels": {
             "time": "After a time", "song": "At a new song",
             "time_or_song": "After a time, or at a new song",
         },
         "help": "What moves to the next theme. New songs need Song recognition, a switch under Analyzer, and are noticed several seconds after they start."},
        {"name": "rotation_seconds", "label": "Each theme for (s)",
         "shown_when": {"field": "rotation_change", "values": ["time", "time_or_song"]},
         "type": "number", "min": ROTATION_SECONDS_MIN, "max": ROTATION_SECONDS_MAX,
         "default": ROTATION_SECONDS_DEFAULT,
         "help": "Seconds from one change to the next, the fade included."},
        {"name": "rotation_fade_seconds", "label": "Theme fade (s)",
         "shown_when": dict(_WHEN_ROTATION),
         "type": "number", "min": 0.0, "max": ROTATION_FADE_SECONDS_MAX,
         "default": ROTATION_FADE_SECONDS_DEFAULT,
         "help": "Seconds a change takes; 0 changes at once. Themes whose colors run the same way, up the bars or across them, blend. Others dim to dark and back."},
    ]


def check_rotation(settings: dict[str, object]) -> None:
    """Check a rotation's settings and make its numbers floats, in place."""

    listed = settings["rotation_themes"]
    if (
        not isinstance(listed, list)
        or len(listed) > MAX_ROTATION_THEMES
        or not all(isinstance(name, str) for name in listed)
        or len(set(listed)) != len(listed)
    ):
        raise LayerSettingsError(
            f"rotation_themes must be a list of at most {MAX_ROTATION_THEMES} different themes",
            field="rotation_themes",
        )
    if not set(listed) <= set(list_themes()):
        raise LayerSettingsError("rotation_themes has a theme that is not registered",
                                 field="rotation_themes")
    if set(listed) & set(PART_NAMES):
        raise LayerSettingsError("rotation_themes can't have the display's shared colors",
                                 field="rotation_themes")
    if (
        not isinstance(settings["rotation_change"], str)
        or settings["rotation_change"] not in ROTATION_CHANGES
    ):
        raise LayerSettingsError(
            "rotation_change must be one of " + ", ".join(ROTATION_CHANGES),
            field="rotation_change",
        )
    settings["rotation_seconds"] = number_setting(
        settings, "rotation_seconds", ROTATION_SECONDS_MIN, ROTATION_SECONDS_MAX
    )
    settings["rotation_fade_seconds"] = number_setting(
        settings, "rotation_fade_seconds", 0.0, ROTATION_FADE_SECONDS_MAX
    )
    if not isinstance(settings["rotation_enabled"], bool):
        raise LayerSettingsError("rotation_enabled must be a boolean", field="rotation_enabled")


def rotation_names(settings: Mapping[str, object]) -> tuple[str, ...]:
    """The themes in the order they show; one when they don't rotate, or for a part."""

    names = [str(settings["theme"])]
    if settings["rotation_enabled"] and names[0] not in PART_NAMES:
        names += settings["rotation_themes"]  # type: ignore[operator]
    return tuple(dict.fromkeys(names))  # its own Theme may be in the list too


def default_shared_colors() -> dict[str, object]:
    """What the display has when a document names no colors."""

    return {
        "theme": "ocean", "scheme": NEIGHBORS, **ROTATION_DEFAULTS, "rotation_themes": [],
    }


SHARED_COLOR_NAMES = frozenset(default_shared_colors())


def shared_colors_descriptor() -> dict[str, object]:
    """What the page draws the settings from, like a layer type's."""

    return {
        "part_themes": list(PART_NAMES),
        "fields": [
            # The page gives it the choices of a layer's Theme, without the parts.
            {"name": "theme", "label": "Theme", "type": "choice", "default": "ocean",
             "help": "What layers with the Main part show, exactly. Support and Accent are worked out from it."},
            {"name": "scheme", "label": "Scheme", "type": "choice", "choices": list(SCHEMES),
             "default": NEIGHBORS,
             "choice_labels": {"family": "Same family", "neighbors": "Neighbors", "opposite": "Opposite"},
             "help": "Same family: one hue at other brightnesses. Neighbors: hues close by. Opposite: the accent comes from across the color wheel. Themes with every hue, such as rainbow, have no opposite, so their accent is near white."},
            *rotation_fields("Move through several themes together: the Theme above first, then the list in order, then again. Every layer with a part changes with it."),
        ],
    }


def normalize_shared_colors(value: Mapping[str, object]) -> dict[str, object]:
    """Validate the complete ``colors`` object of a structure document."""

    if not isinstance(value, Mapping):
        raise LayerSettingsError("colors must be an object")
    exact_fields(value, SHARED_COLOR_NAMES, "colors")
    settings = dict(value)
    theme = settings["theme"]
    if not isinstance(theme, str) or theme not in list_themes():
        raise LayerSettingsError("theme is not registered", field="theme")
    if theme in PART_NAMES:
        raise LayerSettingsError("the shared colors can't come from themselves", field="theme")
    if not isinstance(settings["scheme"], str) or settings["scheme"] not in SCHEMES:
        raise LayerSettingsError("scheme must be one of " + ", ".join(SCHEMES), field="scheme")
    check_rotation(settings)
    return settings


class SharedColors:
    """One plan's shared colors. Its layers draw from it, so they all change together."""

    def __init__(self, settings: Mapping[str, object]) -> None:
        self.names = rotation_names(settings)
        self.by_song = len(self.names) > 1 and settings["rotation_change"] != BY_TIME
        self._fade_seconds = float(settings["rotation_fade_seconds"])  # type: ignore[arg-type]
        self._rotation = Rotation(
            self.names, str(settings["rotation_change"]),
            float(settings["rotation_seconds"]), shared=True,  # type: ignore[arg-type]
        )
        self._sources = tuple(
            PartSource(get_theme(name), str(settings["scheme"])) for name in self.names
        )
        self._album = tuple(s.theme for s in self._sources if isinstance(s.theme, AlbumTheme))
        self._notes = tuple(s.theme for s in self._sources if isinstance(s.theme, NotesTheme))

    def theme(self, part: str, brightness: float) -> BaseTheme:
        """A layer's own theme for ``part``."""

        themes: Sequence[BaseTheme] = [
            self._main(source, brightness) if part == MAIN
            else (SupportPart if part == SUPPORT else AccentPart)(brightness, source)
            for source in self._sources
        ]
        if len(themes) == 1:
            return themes[0]
        return RotatingTheme(themes, self._rotation, self._fade_seconds)

    @staticmethod
    def _main(source: PartSource, brightness: float) -> BaseTheme:
        theme = get_theme(source.theme.name, brightness_boost=brightness)
        if isinstance(theme, DynamicLateralGradientTheme):
            # These start at a random hue, and the layers must show one.
            theme.start_hue = source.theme.start_hue  # type: ignore[attr-defined]
            theme._start_time = source.theme._start_time  # type: ignore[attr-defined]
        return theme

    def update(self, covers: Any, notes: Any, now: float) -> None:
        """Pass a song's and the notes' colors on. Every layer calls it; the first does it."""

        for theme in self._album:
            theme.update(covers, now)
        for theme in self._notes:
            theme.update(notes, now)


__all__ = [
    "ACCENT", "MAX_ROTATION_THEMES", "ROTATION_DEFAULTS", "SHARED_COLOR_NAMES", "SharedColors",
    "check_rotation", "default_shared_colors", "normalize_shared_colors", "rotation_fields",
    "rotation_names", "shared_colors_descriptor",
]
