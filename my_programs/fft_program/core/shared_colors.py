"""The display's shared colors: their settings, and what one plan keeps of them (ADR-0015).

They sit beside the layers in the structure document, as ``colors``. A layer joins by
choosing one of the parts in ``themes/parts.py`` as its theme. A theme rotation has the
same settings here as inside one layer, so their fields and checks are here for both.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import time
from typing import Any

from core.color_motion import (
    BEAT_DELAY_MAX, BEAT_HUE, BEAT_MOVES, MOMENTS_TO, RETURN_SECONDS_DEFAULT, RETURN_SECONDS_MAX, RETURN_SECONDS_MIN, TURN, ColorMotion,
)
from core.color_drift import DRIFTS, OFF, SPEED_DEFAULT, SPEED_MAX, SPEED_MIN, WAIT_DEFAULT, WAIT_MAX, WAIT_MIN
from core.setting_checks import LayerSettingsError, exact_fields, number_setting
from themes import get_theme, list_themes
from themes.album import AlbumTheme
from themes.base import BaseTheme
from themes.color_map import DIM_MAX, EVEN, LIGHT_MIN, LINKED, STILL, ColorMap, Look, Shift, carried_over
from themes.gradients import DynamicLateralGradientTheme
from themes.harmony import (
    ANGLES, DISTANCE, DISTANCE_MAX, FREE, NEIGHBORS, SAME, SCHEMES, TETRAD, TOPS, TRIAD, Harmony,
)
from themes.notes import NotesTheme
from themes.parts import COLOR1, PART_NAMES, PartSource, part_theme
from themes.rotation import (
    BY_TIME, ROTATION_CHANGES, WITH_MOMENT, WITH_SONG, WITH_TIME, RotatingTheme, Rotation,
)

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
             "moment": "At a big moment", "time_or_moment": "After a time, or at a big moment",
         },
         "help": "What moves to the next theme. New songs need Song recognition, a switch under Analyzer, and are noticed several seconds after they start. A big moment is when the music gets much louder at once, or the bass comes back."},
        {"name": "rotation_seconds", "label": "Each theme for (s)",
         "shown_when": {"field": "rotation_change", "values": list(WITH_TIME)},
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
        raise LayerSettingsError("rotation_themes can't have the Mood Colors",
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


FROM_THEME, FROM_MAP = "theme", "map"
SOURCES = (FROM_THEME, FROM_MAP)
_WHEN_THEME = {"field": "source", "values": [FROM_THEME]}
_WITH_DISTANCE = {"field": "scheme", "values": [NEIGHBORS, TRIAD, TETRAD]}
MAX_POINTS = 2
# How far the music moves the map's colors, and by what (``color_motion.py``).
BY_TONE, BY_NOTES = "tone", "notes"
MUSIC_HUES = (BY_TONE, BY_NOTES)  # what ``music_tone``, which moves the hue, goes by
MUSIC_DEFAULTS: dict[str, object] = {
    "music_influence": 0.0,
    "music_loudness": True, "music_loudness_returns": True,
    "music_tone": True, "music_hue": BY_TONE, "music_tone_returns": True,
    "music_moments": False, "music_moments_to": TURN, "music_moods": [], "music_moments_return": True,
    "music_moments_on_beat": True,
    "music_beat": False, "music_beat_moves": BEAT_HUE, "music_beat_amount": 0.5, "music_beat_delay_ms": 0.0,
    "music_return_seconds": RETURN_SECONDS_DEFAULT,
}
# The colors wander or jump by themselves (``color_drift.py``).
DRIFT_DEFAULTS: dict[str, object] = {
    "drift": OFF, "drift_speed": SPEED_DEFAULT, "drift_jump_seconds": WAIT_DEFAULT, "drift_jump_random": False,
}

# The moods a big moment can go to: copies, so a scene needs no saved ones (ADR-0020).
MAX_MUSIC_MOODS, MAX_MOOD_NAME = 8, 64


def default_shared_colors() -> dict[str, object]:
    """What the display has when a document names no colors."""

    return {
        "source": FROM_THEME, "theme": "ocean",
        "points": [{"hue": 250.0, "strength": 1.0, "light": 1.0}],
        "top": SAME, "top_distance": DISTANCE, "top_white": 1.0, "blend": list(EVEN),
        "own_blends": list(LINKED), "bottom_dim": 0.0,
        "scheme": NEIGHBORS, "distance": DISTANCE, "complement": False, "angles": list(ANGLES),
        **DRIFT_DEFAULTS, **MUSIC_DEFAULTS, "music_moods": [], **ROTATION_DEFAULTS, "rotation_themes": [],
    }


SHARED_COLOR_NAMES = frozenset(default_shared_colors())
# What can be steered while the colors come from the map, together a ``Look``.
LOOK_NAMES = ("points", "top", "top_distance", "top_white", "blend", "own_blends", "bottom_dim", "scheme", "distance", "complement", "angles")
_PLACED = ("points", "top", "top_distance", "top_white", "blend", "own_blends", "bottom_dim", "angles")  # of those, what has no field
_PLACED += (*DRIFT_DEFAULTS, *MUSIC_DEFAULTS)


def shared_colors_descriptor() -> dict[str, object]:
    """What the page draws the settings from, like a layer type's."""

    rotation = rotation_fields("Move through several themes together: the Theme above first, then the list in order, then again. Every layer with a part changes with it.")
    rotation[0]["shown_when"] = dict(_WHEN_THEME)
    return {
        "part_themes": list(PART_NAMES),
        # Not fields: the Color Driver page has controls of its own for them.
        "placed": {name: default_shared_colors()[name] for name in _PLACED},
        "look": list(LOOK_NAMES),  # what each of the music's moods consists of
        "max_music_moods": MAX_MUSIC_MOODS,
        "fields": [
            {"name": "source", "label": "Colors from", "type": "choice", "choices": list(SOURCES),
             "default": FROM_THEME,
             "choice_labels": {"theme": "A theme", "map": "The wheel"},
             "help": "What Color 1 is: a theme, or colors picked on the wheel, which can be steered."},
            # The page gives it the choices of a layer's Theme, without the parts.
            {"name": "theme", "label": "Theme", "type": "choice", "default": "ocean",
             "shown_when": dict(_WHEN_THEME),
             "help": "What layers with Color 1 show, exactly. Colors 2 to 4 are the same, turned round the color wheel."},
            # With the map, the Color Driver page has this and what depends on it.
            {"name": "scheme", "label": "Scheme", "type": "choice", "choices": list(SCHEMES),
             "default": NEIGHBORS, "shown_when": dict(_WHEN_THEME),
             "choice_labels": {
                 "family": "One hue", "neighbors": "Adjacent", "opposite": "Opposite",
                 "triad": "Triad", "tetrad": "Tetrad", "free": "Free",
             },
             "help": "How far round the color wheel Colors 2 to 4 are turned from Color 1. Nothing else about them changes.",
             "choice_help": {
                 "family": "All of them are Color 1.",
                 "neighbors": "Color 2 on one side of Color 1 and Color 3 on the other.",
                 "opposite": "The others from across the wheel.",
                 "triad": "Colors 2 and 3 on either side of the opposite.",
                 "tetrad": "Two pairs of opposites, so all four differ.",
                 "free": "Each where the Color Driver page put it.",
             }},
            {"name": "distance", "label": "Angle (°)", "type": "number",
             "min": -DISTANCE_MAX, "max": DISTANCE_MAX, "default": DISTANCE,
             "shown_when": dict(_WITH_DISTANCE),
             "help": "How far apart the scheme's hues lie. Below 0 the scheme is mirrored."},
            {"name": "complement", "label": "Enable Color 4", "type": "boolean", "default": False,
             "shown_when": {"field": "scheme", "values": [NEIGHBORS, TRIAD]},
             "help": "Color 4 is the one across the wheel from Color 1. Off, it is the same as Color 3."},
            *rotation,
        ],
    }


def normalize_shared_colors(value: Mapping[str, object]) -> dict[str, object]:
    """Validate the complete ``colors`` object of a structure document."""

    if not isinstance(value, Mapping):
        raise LayerSettingsError("colors must be an object")
    # Scenes from before these lack them.
    settings = {"top_white": 1.0, "bottom_dim": 0.0, "blend": list(EVEN), "own_blends": list(LINKED), **DRIFT_DEFAULTS, **MUSIC_DEFAULTS, **value}
    exact_fields(settings, SHARED_COLOR_NAMES, "colors")
    if not isinstance(settings["source"], str) or settings["source"] not in SOURCES:
        raise LayerSettingsError("source must be one of " + ", ".join(SOURCES), field="source")
    theme = settings["theme"]
    if not isinstance(theme, str) or theme not in list_themes():
        raise LayerSettingsError("theme is not registered", field="theme")
    if theme in PART_NAMES:
        raise LayerSettingsError("the shared colors can't come from themselves", field="theme")
    check_look(settings)
    settings["music_influence"] = number_setting(settings, "music_influence", 0.0, 1.0)
    settings["music_return_seconds"] = number_setting(
        settings, "music_return_seconds", RETURN_SECONDS_MIN, RETURN_SECONDS_MAX)
    settings["drift_speed"] = number_setting(settings, "drift_speed", SPEED_MIN, SPEED_MAX)
    settings["drift_jump_seconds"] = number_setting(settings, "drift_jump_seconds", WAIT_MIN, WAIT_MAX)
    settings["music_beat_amount"] = number_setting(settings, "music_beat_amount", 0.0, 1.0)
    settings["music_beat_delay_ms"] = number_setting(settings, "music_beat_delay_ms", -BEAT_DELAY_MAX, BEAT_DELAY_MAX)
    for name, choices in (("music_hue", MUSIC_HUES), ("music_moments_to", MOMENTS_TO), ("music_beat_moves", BEAT_MOVES), ("drift", DRIFTS)):
        if not isinstance(settings[name], str) or settings[name] not in choices:
            raise LayerSettingsError(f"{name} must be one of " + ", ".join(choices), field=name)
    settings["music_moods"] = _moods(settings["music_moods"])
    for name, default in {**DRIFT_DEFAULTS, **MUSIC_DEFAULTS}.items():
        if isinstance(default, bool) and not isinstance(settings[name], bool):
            raise LayerSettingsError(f"{name} must be a boolean", field=name)
    check_rotation(settings)
    return settings


def _moods(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or len(value) > MAX_MUSIC_MOODS:
        raise LayerSettingsError(f"music_moods must be a list of at most {MAX_MUSIC_MOODS} moods", field="music_moods")
    moods = []
    for mood in value:
        if not isinstance(mood, Mapping):
            raise LayerSettingsError("each of the music_moods must be an object", field="music_moods")
        mood = dict(mood)
        try:
            exact_fields(mood, frozenset(("name", *LOOK_NAMES)), "a mood")
            check_look(mood)
        except LayerSettingsError as exc:
            raise LayerSettingsError(f"music_moods: {exc}", field="music_moods") from exc
        name = mood["name"]
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_MOOD_NAME:
            raise LayerSettingsError(f"music_moods: a name must have 1 to {MAX_MOOD_NAME} characters", field="music_moods")
        moods.append(mood)
    if len({mood["name"] for mood in moods}) != len(moods):
        raise LayerSettingsError("music_moods: each mood needs a name of its own", field="music_moods")
    return moods


def check_look(settings: dict[str, object]) -> None:
    """Check what a ``Look`` is made of and make its numbers floats, in place."""

    for name, choices in (("top", TOPS), ("scheme", SCHEMES)):
        if not isinstance(settings[name], str) or settings[name] not in choices:
            raise LayerSettingsError(f"{name} must be one of " + ", ".join(choices), field=name)
    settings["points"] = _points(settings["points"])
    if (len(settings["points"]) == MAX_POINTS) != (settings["top"] == FREE):  # type: ignore[arg-type]
        raise LayerSettingsError("points must be two when top is free, or else one", field="points")
    for name in ("distance", "top_distance"):
        settings[name] = number_setting(settings, name, -DISTANCE_MAX, DISTANCE_MAX)
    settings["bottom_dim"] = number_setting(settings, "bottom_dim", 0.0, DIM_MAX)
    settings["top_white"] = number_setting(settings, "top_white", 0.0, 1.0)
    settings["blend"] = _blend(settings["blend"], "blend")
    own = settings["own_blends"]
    if not isinstance(own, list) or len(own) != len(LINKED):
        raise LayerSettingsError(f"own_blends must be a list of {len(LINKED)}, null for a color that has blend", field="own_blends")
    settings["own_blends"] = [None if blend is None else _blend(blend, "own_blends") for blend in own]
    if not isinstance(settings["complement"], bool):
        raise LayerSettingsError("complement must be a boolean", field="complement")
    angles = settings["angles"]
    if not isinstance(angles, list) or len(angles) != len(ANGLES):
        raise LayerSettingsError(f"angles must be a list of {len(ANGLES)} numbers", field="angles")
    settings["angles"] = [number_setting({"angles": angle}, "angles", -180.0, 180.0) for angle in angles]


def _blend(blend: object, name: str) -> list[float]:
    if not isinstance(blend, list) or len(blend) != len(EVEN):
        raise LayerSettingsError(f"{name} must have {len(EVEN)} numbers", field=name)
    blend = [number_setting({name: place}, name, 0.0, 1.0) for place in blend]
    if blend != sorted(blend):
        raise LayerSettingsError(f"{name} must go up", field=name)
    return blend


def harmony_of(settings: Mapping[str, Any]) -> Harmony:
    return Harmony(settings["scheme"], settings["distance"], settings["complement"],
                   tuple(settings["angles"]))  # type: ignore[arg-type]


def look_of(settings: Mapping[str, Any]) -> Look:
    points = tuple((point["hue"], point["strength"], point["light"]) for point in settings["points"])
    return Look(points, settings["top"], settings["top_distance"], harmony_of(settings),
                settings["bottom_dim"], tuple(settings["blend"]), settings["top_white"],
                tuple(own and tuple(own) for own in settings["own_blends"]))


def look_settings(look: Look) -> dict[str, object]:
    """The other way round, for a report."""

    harmony = look.harmony
    return {"points": [point_report(point) for point in look.points], "top": look.top,
            "top_distance": look.top_distance, "top_white": look.top_white, "blend": list(look.blend),
            "own_blends": [own and list(own) for own in look.own_blends], "bottom_dim": look.bottom_dim,
            "scheme": harmony.scheme, "distance": harmony.distance,
            "complement": harmony.complement, "angles": list(harmony.angles)}


def point_report(point: Sequence[float]) -> dict[str, float]:
    return {"hue": round(point[0], 2), "strength": round(point[1], 4), "light": round(point[2], 4)}


def _points(value: object) -> list[dict[str, float]]:
    """The bottom's point, and the top's when it has its own."""

    if not isinstance(value, list) or not 1 <= len(value) <= MAX_POINTS:
        raise LayerSettingsError(f"points must be a list of 1 to {MAX_POINTS} points", field="points")
    points = []
    for point in value:
        if not isinstance(point, Mapping):
            raise LayerSettingsError("each of the points must be an object", field="points")
        try:
            points.append(point_settings(point))
        except LayerSettingsError as exc:
            raise LayerSettingsError(f"points: {exc}", field="points") from exc
    return points


def point_settings(value: Mapping[str, object]) -> dict[str, float]:
    exact_fields(value, frozenset({"hue", "strength", "light"}), "point")
    return {"hue": number_setting(value, "hue", 0.0, 360.0),
            "strength": number_setting(value, "strength", 0.0, 1.0),
            "light": number_setting(value, "light", LIGHT_MIN, 1.0)}


class SharedColors:
    """One plan's shared colors. Its layers draw from it, so they all change together."""

    def __init__(
        self, settings: Mapping[str, object], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.from_map = settings["source"] == FROM_MAP
        # There with a theme too, so going to one and back keeps where it was steered.
        self.map = ColorMap(look_of(settings), clock)
        self.motion = ColorMotion(settings, self.map, [
            (str(mood["name"]), look_of(mood)) for mood in settings["music_moods"]])  # type: ignore[attr-defined]
        self.names = () if self.from_map else rotation_names(settings)
        self.by_song = len(self.names) > 1 and settings["rotation_change"] in WITH_SONG
        self.by_moment = len(self.names) > 1 and settings["rotation_change"] in WITH_MOMENT
        self._fade_seconds = float(settings["rotation_fade_seconds"])  # type: ignore[arg-type]
        self._rotation = Rotation(
            self.names or ("",), str(settings["rotation_change"]),
            float(settings["rotation_seconds"]), shared=True,  # type: ignore[arg-type]
        )
        self._sources = tuple(PartSource(get_theme(name), harmony_of(settings)) for name in self.names)
        self._album = tuple(s.theme for s in self._sources if isinstance(s.theme, AlbumTheme))
        self._notes = tuple(s.theme for s in self._sources if isinstance(s.theme, NotesTheme))

    def theme(self, part: str, brightness: float) -> BaseTheme:
        """A layer's own theme for ``part``."""

        if self.from_map:
            return part_theme(part, brightness, self.map)
        themes: Sequence[BaseTheme] = [
            self._first(source, brightness) if part == COLOR1
            else part_theme(part, brightness, source)
            for source in self._sources
        ]
        if len(themes) == 1:
            return themes[0]
        return RotatingTheme(themes, self._rotation, self._fade_seconds)

    def adopt(self, previous: "SharedColors") -> None:
        """Keep what was steered over an edit (its layers keep a rotation)."""

        now = self.map.clock()
        previous.map.pause(False, now)  # frozen, it is stopped again at once
        home, state = self.map.state.home, previous.map.state
        if not (previous.from_map and self.from_map):  # with a theme the document's scheme is what shows
            state = state._replace(look=state.look._replace(harmony=home.harmony))
        self.map.state = carried_over(home, state, now)
        self.motion.adopt(previous.motion)

    @staticmethod
    def _first(source: PartSource, brightness: float) -> BaseTheme:
        """The theme itself, which can run both ways."""
        theme = get_theme(source.theme.name, brightness_boost=brightness)
        if isinstance(theme, DynamicLateralGradientTheme):
            # These start at a random hue, and the layers must show one.
            theme.start_hue = source.theme.start_hue  # type: ignore[attr-defined]
            theme._start_time = source.theme._start_time  # type: ignore[attr-defined]
        return theme

    def update(self, covers: Any, notes: Any, now: float) -> None:
        """Pass a song's and the notes' colors on. Every layer calls it; the first does it."""

        if self.from_map:
            self.motion.update(now)
            self.map.look(now)
        for theme in self._album:
            theme.update(covers, now)
        for theme in self._notes:
            theme.update(notes, now)


def preview(look: Look, shift: Shift = STILL) -> dict[str, list[dict[str, object]]]:
    """Each color as a theme's stops, once ``look`` has arrived. Any thread may ask."""

    source = ColorMap(look, lambda: 0.0)
    if shift != STILL:
        source.shift = shift
        source.look(0.0)
    return {f"color{part + 1}": [{"position": place, "color": list(rgb)} for place, rgb in source.stops(part)[0]]
            for part in range(len(PART_NAMES))}


__all__ = [
    "FROM_MAP", "FROM_THEME", "LOOK_NAMES", "MAX_ROTATION_THEMES", "MUSIC_DEFAULTS", "ROTATION_DEFAULTS",
    "SHARED_COLOR_NAMES", "SharedColors", "check_look", "check_rotation", "default_shared_colors",
    "look_of", "look_settings", "normalize_shared_colors", "point_report", "preview",
    "rotation_fields", "rotation_names", "shared_colors_descriptor",
]
