"""The ``notes`` layer type: the 12 notes as a grid of letters, as bars, or on a music staff
(ADR-0032).

The bars are a bars layer's own, on the notes projection. The grid and the staff go by hits:
a note that gets suddenly louder (``core/level_hits.py``). On the grid its letter lights up
and fades; on the staff it comes in at the right and moves left. The staff needs to know
which octave a note is in, so it reads every key from C2 to C6 by itself and leaves out what is
an overtone of a key hit just before.

Each frame of those two ``prepare`` feeds the theme, reads 12 or 49 numbers, and moves what
it shows; only a change makes the picture again, in a buffer of its own. Named allocations:
the lists of a frame's levels and hits, and for each new picture what
``core/picture_painter.py`` names.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
import copy
import math
from typing import Any, Callable

import numpy as np  # type: ignore

from core.analysis_plan import (
    FREQUENCY_SCALE_KEYS,
    FREQUENCY_SCALE_NOTES,
    NOISE_FLOOR_DBFS_DEFAULT,
    NOISE_FLOOR_DBFS_MAX,
    NOISE_FLOOR_DBFS_MIN,
)
from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.clock_layer import GLYPHS, GLYPH_HEIGHT
from core.layer_analysis import (
    LAYER_ANALYSIS_FIELDS, LAYER_ANALYSIS_WINDOWS, NOISE_FLOOR_FROM_FIELD, layer_analysis,
)
from core.layer_plan import (
    BRIGHTNESS_DEFAULT,
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    FALL_SECONDS_DEFAULT,
    GAIN_DEFAULT,
    GAIN_MAX,
    GAIN_MIN,
    SMOOTHING_SECONDS_MAX,
    LayerBuildContext,
    LayerPlanCompilationError,
    LayerRuntimeComponents,
    LayerSettingsError,
    LayerType,
    LayerTypeRuntime,
    bars_presentation,
    current_bars_settings_descriptor,
    direct_bars,
)
from core.level_hits import NEAR_LOUDEST_DB, NOTE_STRONG_DB, LevelHits
from core.notes import NOTE_COUNT, NOTE_NAMES, note_columns
from core.output import DIRECT_OUTPUT_PATH
from core.particles import ParticlePool
from core.picture_painter import PicturePainter
from core.runtime_graph import thaw_settings
from core.setting_checks import exact_fields, number_setting
from core.theme_feed import ThemeFeed
from themes import list_themes


NOTES_LAYER_TYPE = "notes"
GRID, BARS, STAFF = "grid", "bars", "staff"
LOWEST_HZ, HIGHEST_HZ = 20.0, 8000.0

# A longer gap between frames (a hidden layer shown again, a stall) makes nothing a hit.
MAX_FRAME_SECONDS = 0.25
WEAKEST_LIGHT = 0.6  # of the smallest hit, when the biggest one is 1
# Where in its theme a note is: from the first height, when it goes out, to the second.
LOW_HEIGHT, TOP_HEIGHT = 0.3, 0.65
COLOR_SECONDS = 0.05  # moving themes are looked at this often
# The middle of each note's bar, as a part of the width: themes that go across go by it.
_LIT, _NOTE = note_columns(64)
_PLACES = tuple((float(_LIT[_NOTE == note].mean()) + 0.5) / 64 for note in range(NOTE_COUNT))
_SHARP = ((0, 0), (2, 0), (0, 1), (1, 1), (2, 1), (0, 2), (2, 2), (0, 3), (1, 3), (2, 3), (0, 4), (2, 4))

# ---- The staff: panel rows from the top, for a panel 64 high ----------------------------
KEYS = 49  # C2 to C6
STAFF_HEIGHT = 64
_C2_ROW = 61  # a line or a space further up is 2 rows higher
_STEP_OF_NOTE = (0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6)  # C C# D D# E F F# G G# A A# B
_SHARP_NOTES = frozenset((1, 3, 6, 8, 10))
_LINES = tuple(_C2_ROW - 2 * step for step in (4, 6, 8, 10, 12, 16, 18, 20, 22, 24))  # G2-A3, E4-F5
_CLEFS = {  # the top row, then the rows
    11: """....##..
...#..#.
...#..#.
...#..#.
...#..#.
...#.##.
...###..
..###...
.###....
##.#....
#..#....
#..####.
#.##...#
#.#.#..#
#.#.#..#
.#..#..#
..#####.
....#...
....#...
.##.#...
.##.#...
..##....""",
    37: """..####...
.#....#..
##....#.#
###...#..
.#....#..
......#..
.....#..#
.....#...
....#....
...#.....
.##......""",
}
CLEF_WIDTH = 10
CLEF_BRIGHTNESS = 2.0  # of the lines'
# Cells of a note around its left edge and its row: the head, the stem, and the sharp.
_HEAD = tuple((x, y) for x, y in (
    (1, -1), (2, -1), (3, -1), (0, 0), (1, 0), (2, 0), (3, 0), (0, 1), (1, 1), (2, 1)))
_STEM_UP = tuple((3, -y) for y in range(2, 8))
_STEM_DOWN = tuple((0, y) for y in range(2, 8))
_HEAD_WIDTH = 4
# Notes this close together in time are one chord, one above the other.
CHORD_SECONDS = 0.06
# A key that is hit this soon after one below it, and this many keys up, is its overtone. So a
# note is also left out when it is really played together with one an octave under it.
OVERTONE_SECONDS = 0.12
_OVERTONES = (12, 19, 24, 28, 31, 34, 36)  # the 2nd to the 8th partial
MAX_STAFF_NOTES = 256

_READING = {
    "aggregation": "mean",
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}


def notes_settings_descriptor() -> dict[str, object]:
    grid = {"field": "display", "values": [GRID]}
    bars = {"field": "display", "values": [BARS]}
    staff = {"field": "display", "values": [STAFF]}
    by_hits = {"field": "display", "values": [GRID, STAFF]}
    part, strength = (dict(field, group="listening") for field in LAYER_ANALYSIS_FIELDS[:2])
    part["help"] = (
        "Which part of the music the notes are read from. A drum sounds in all 12 notes at "
        "once. The split is a good guess: some of the other part always gets through."
    )
    return {
        "groups": [
            {"id": "display", "label": "Display"},
            # Not "analysis": the page would take the bars' sections for it.
            {"id": "listening", "label": "Listening"},
        ],
        "fields": [
            {"name": "display", "label": "Show as", "group": "display",
             "type": "choice", "choices": [GRID, BARS, STAFF], "default": GRID,
             "choice_labels": {GRID: "Grid of letters", BARS: "Bars", STAFF: "Music staff"},
             "choice_help": {
                 GRID: "12 letters, C at the top left to B at the bottom right. A note's letter lights up when it's hit, and fades.",
                 BARS: "12 bars, C to B, as high as each note is loud.",
                 STAFF: "each note comes in at the right when it's hit, and moves left. The treble clef is at the top and the bass clef below it.",
             },
             "help": "The grid and the bars put all octaves of a note together."},
            # No choice_metadata: the page reads the bars' Theme field's (docs/known-issues.md).
            {"name": "theme", "label": "Theme", "group": "display",
             "type": "choice", "choices": list_themes(), "default": "notes_each",
             "help": "The notes' colors. notes_each gives each of the 12 its own. A theme that goes across the panel is spread from C to B."},
            {"name": "brightness", "label": "Layer brightness", "group": "display",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Dims the layer. The panel's LED brightness still applies on top."},
            {"name": "fade_seconds", "label": "Fade (s)", "group": "display",
             "type": "number", "min": 0.1, "max": 10.0, "default": 1.0, "shown_when": grid,
             "help": "How long a letter takes to go out after its note was hit."},
            {"name": "scroll_speed", "label": "Speed (pixels/s)", "group": "display",
             "type": "number", "min": 4.0, "max": 60.0, "default": 16.0, "shown_when": staff,
             "help": "How fast the notes move left. Faster spreads them out; slower shows more of the song at once."},
            {"name": "rest_brightness", "label": "Brightness at rest", "group": "display",
             "type": "number", "min": 0.0, "max": 0.5, "default": 0.2, "shown_when": by_hits,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "How bright the letters that aren't lit are, or the lines of the staff. At 0 they are dark."},
            {"name": "gradient", "label": "Gradient", "group": "display",
             "type": "boolean", "default": False, "shown_when": bars,
             "help": "On: each pixel gets its own color along the bar. Off: one color per bar."},
            {"name": "overflow", "label": "Overflow", "group": "display",
             "type": "boolean", "default": True, "shown_when": bars,
             "help": "On: loud bars wrap past the top in layered colors. Off: bars stop at the top."},
            {"name": "gain", "label": "Gain", "group": "display",
             "type": "number", "min": GAIN_MIN, "max": GAIN_MAX, "default": GAIN_DEFAULT,
             "shown_when": bars,
             "help": "How high the bars go. They follow the music's recent loudness by themselves."},
            {"name": "smoothing_fall_seconds", "label": "Fall (s)", "group": "display",
             "type": "number", "min": 0.0, "max": SMOOTHING_SECONDS_MAX,
             "default": FALL_SECONDS_DEFAULT, "shown_when": bars,
             "help": "How slowly the bars come down. Higher leaves a longer tail; 0 is instant."},
            part,
            strength,
            {"name": "min_freq", "label": "Min Hz", "group": "listening",
             "type": "number", "min": LOWEST_HZ, "max": HIGHEST_HZ, "default": 80.0,
             "help": "Lower sound is left out. Raise it to about 200 to follow a melody and not the bass."},
            {"name": "max_freq", "label": "Max Hz", "group": "listening",
             "type": "number", "min": LOWEST_HZ, "max": HIGHEST_HZ, "default": 2000.0,
             "help": "Higher sound is left out. Up there most of it is overtones, which belong to other notes than the one played."},
            {"name": "note_window", "label": "Window (samples)", "group": "listening",
             "type": "choice", "choices": list(LAYER_ANALYSIS_WINDOWS[-3:]), "default": "4096",
             "help": "Longer tells neighboring notes apart better, but hears a new one later: 2048 is the fastest, and mixes up low notes."},
            {"name": "jump_db", "label": "Jump needed (dB)", "group": "listening",
             "type": "number", "min": 1.0, "max": 24.0, "default": 6.0, "shown_when": by_hits,
             "help": "How much louder than it usually is a note must get to count as hit. Lower shows more notes, and more wrong ones."},
            {**NOISE_FLOOR_FROM_FIELD, "group": "listening"},
            {"name": "noise_floor_dbfs", "label": "Noise floor (dBFS)", "group": "listening",
             "type": "number", "min": NOISE_FLOOR_DBFS_MIN, "max": NOISE_FLOOR_DBFS_MAX,
             "default": NOISE_FLOOR_DBFS_DEFAULT,
             "help": "Sound below this counts as silence. Raise it if notes show in a quiet room."},
        ],
    }


_FIELDS: tuple[Mapping[str, Any], ...] = tuple(
    notes_settings_descriptor()["fields"]  # type: ignore[arg-type]
)
NOTES_SETTING_NAMES = frozenset(field["name"] for field in _FIELDS)
# A bars layer's settings that this one has too; the rest keep that one's defaults.
_BARS_SETTINGS = ("theme", "brightness", "gradient", "overflow", "gain", "smoothing_fall_seconds")


def normalize_notes_settings(
    value: Mapping[str, object], output_backend: str
) -> dict[str, object]:
    """Validate one complete notes settings object against the descriptor."""

    del output_backend  # the type lists only direct
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    exact_fields(value, NOTES_SETTING_NAMES)
    normalized: dict[str, object] = {}
    for field in _FIELDS:
        name, kind = field["name"], field["type"]
        item = value[name]
        if kind == "choice":
            # Custom themes join the list after this module is loaded.
            choices = list_themes() if name == "theme" else field["choices"]
            if not isinstance(item, str) or item not in choices:
                raise LayerSettingsError(f"{name} is not one of its choices", field=name)
        elif kind == "boolean":
            if not isinstance(item, bool):
                raise LayerSettingsError(f"{name} must be true or false", field=name)
        else:
            item = number_setting(value, name, field["min"], field["max"])
        normalized[name] = item
    if normalized["max_freq"] <= normalized["min_freq"]:  # type: ignore[operator]
        raise LayerSettingsError("max_freq must be greater than min_freq", field="max_freq")
    return normalized


class NoteGrid:
    """Twelve letters, each in a cell that lights up and fades."""

    def __init__(self, settings: Mapping[str, Any], width: int, height: int) -> None:
        self._fade = settings["fade_seconds"]
        self._rest = settings["rest_brightness"]
        self.light = [0.0] * NOTE_COUNT
        # What each pixel shows: 0 nothing, then the cells, then the letters.
        self._shows = self._lay_out(width, height)
        self._colors = np.zeros((1 + 2 * NOTE_COUNT, 3), np.uint8)
        self._last = self._colors.copy()

    @staticmethod
    def _lay_out(width: int, height: int) -> np.ndarray:
        shows = np.zeros((height, width), np.intp)
        across, down = (4, 3) if width >= height else (3, 4)
        scale = max(1, min(width // across // 8, height // down // 8))
        for note, name in enumerate(NOTE_NAMES):
            column, row = note % across, note // across
            left, right = (width * (column + side) // across for side in (0, 1))
            top, bottom = (height * (row + side) // down for side in (0, 1))
            shows[top:bottom - 1, left:right - 1] = 1 + note  # a dark line between two
            glyph_width, cells = GLYPHS[name[0]]
            sharp = len(name) > 1
            wide = glyph_width * scale + (1 + 3 if sharp else 0)
            x = left + (right - 1 - left - wide + 1) // 2
            y = top + (bottom - 1 - top - GLYPH_HEIGHT * scale + 1) // 2
            spots = [
                (x + cell_x * scale + dx, y + cell_y * scale + dy)
                for cell_x, cell_y in cells for dx in range(scale) for dy in range(scale)
            ]
            if sharp:
                spots += [(x + glyph_width * scale + 1 + dx, y + dy) for dx, dy in _SHARP]
            for spot_x, spot_y in spots:
                if left <= spot_x < right and top <= spot_y < bottom:
                    shows[spot_y, spot_x] = 1 + NOTE_COUNT + note
        return shows

    def hit(self, note: int, strength: float, _color: Any, _now: float) -> None:
        self.light[note] = max(self.light[note], WEAKEST_LIGHT + (1.0 - WEAKEST_LIGHT) * strength)

    def step(self, seconds: float, _now: float, color_of: Callable[[int, float], Any]) -> bool:
        """Fade by this much time; whether that changes the picture."""
        colors, faded = self._colors, seconds / self._fade
        for note, light in enumerate(self.light):
            light = self.light[note] = max(0.0, light - faded)
            bright = light * light
            lit = color_of(note, LOW_HEIGHT + (TOP_HEIGHT - LOW_HEIGHT) * light)
            resting = color_of(note, TOP_HEIGHT)
            # The letter is dark in a lit cell, and lit in a dark one.
            letter = self._rest if bright < self._rest * 0.5 else 0.0
            for channel in range(3):
                colors[1 + note, channel] = int(lit[channel] * bright)
                colors[1 + NOTE_COUNT + note, channel] = int(resting[channel] * letter)
        if np.array_equal(colors, self._last):
            return False
        self._last[:] = colors
        return True

    def paint(self, picture: np.ndarray) -> None:
        np.take(self._colors, self._shows, axis=0, out=picture)

    def adopt(self, previous: "NoteGrid") -> None:
        self.light = list(previous.light)


def _extra_lines(key: int) -> tuple[int, ...]:
    """The rows of the short lines that a key needs beside the five of its staff."""
    step = 7 * (key // NOTE_COUNT) + _STEP_OF_NOTE[key % NOTE_COUNT]
    steps = [line for line in (0, 2) if line >= step]
    steps += [14] if step == 14 else []
    steps += [line for line in (26, 28) if line <= step]
    return tuple(_C2_ROW - 2 * line for line in steps)


def _shape_of_key(key: int) -> tuple[tuple[int, int], ...]:
    """The cells of one key's note, as columns from its left edge and rows of the panel."""
    octave, note = divmod(key, NOTE_COUNT)
    step = 7 * octave + _STEP_OF_NOTE[note]
    row = _C2_ROW - 2 * step
    # Stems turn at the middle line of the staff that the note is on.
    up = step < 20 if step >= 14 else step < 8
    cells = [(x, row + y) for x, y in (*_HEAD, *(_STEM_UP if up else _STEM_DOWN))]
    if note in _SHARP_NOTES:
        cells += [(x - 4, row + y - 2) for x, y in _SHARP]
    return tuple(cells)


class NoteStaff:
    """A treble and a bass staff that the notes move along."""

    def __init__(self, settings: Mapping[str, Any], width: int, height: int) -> None:
        self._speed = settings["scroll_speed"]
        self._width, self._height = width, height
        self._top = (height - STAFF_HEIGHT) // 2
        # Each key's short lines, and then its note.
        self._keys = tuple(
            (self._cells([(x, row) for row in _extra_lines(key) for x in range(-1, 5)]),
             self._cells(_shape_of_key(key)))
            for key in range(KEYS)
        )
        line = 255.0 * settings["rest_brightness"] * settings["brightness"]
        self._line = int(line)
        self._still = np.zeros((height, width, 3), np.uint8)
        rows, columns = self._cells([(x, row) for row in _LINES for x in range(width)])
        self._still[rows, columns] = self._line
        rows, columns = self._cells([
            (x + 1, top + y) for top, clef in _CLEFS.items()
            for y, cells in enumerate(clef.split()) for x, cell in enumerate(cells) if cell == "#"
        ])
        self._still[rows, columns] = min(255, int(line * CLEF_BRIGHTNESS))
        # Each note: when it came, its key, and its color.
        self.notes: deque[tuple[float, int, tuple[int, int, int]]] = deque(maxlen=MAX_STAFF_NOTES)
        self._moved: tuple[int, ...] | None = None
        self._hit_at = [-math.inf] * KEYS

    def _cells(self, cells: Iterable[tuple[int, int]]) -> tuple[np.ndarray, np.ndarray]:
        """The rows and columns of (column, row) cells, without those above or below the panel."""
        on = [(row + self._top, x) for x, row in cells if 0 <= row + self._top < self._height]
        rows, columns = np.array(on, np.intp).reshape(-1, 2).T
        return rows, columns

    def hit(self, key: int, _strength: float, color: Any, now: float) -> None:
        # Within a frame the lower keys come first.
        self._hit_at[key] = now
        if any(key >= up and now - self._hit_at[key - up] < OVERTONE_SECONDS for up in _OVERTONES):
            return
        # One chord stands in one place, also when its notes are heard a frame or two apart.
        last = self.notes[-1][0] if self.notes else -math.inf
        born = last if 0.0 <= now - last < CHORD_SECONDS else now
        self.notes.append((born, key, tuple(map(int, color))))

    def step(self, _seconds: float, now: float, _color_of: Any) -> bool:
        """Move the notes; whether that changes the picture."""
        notes, far = self.notes, self._width - CLEF_WIDTH + _HEAD_WIDTH
        while notes and (now - notes[0][0]) * self._speed > far:
            notes.popleft()
        moved = tuple(int((now - born) * self._speed) for born, _key, _color in notes)
        if moved == self._moved:
            return False
        self._moved = moved
        return True

    def paint(self, picture: np.ndarray) -> None:
        picture[:] = self._still
        right = self._width - _HEAD_WIDTH
        for (_born, key, color), moved in zip(self.notes, self._moved or ()):
            left = right - moved
            lines, shape = self._keys[key]
            for (rows, columns), ink in ((lines, self._line), (shape, color)):
                if len(rows):
                    columns = columns + left
                    if moved < _HEAD_WIDTH or left < CLEF_WIDTH + _HEAD_WIDTH:  # partly outside
                        on = (columns >= CLEF_WIDTH) & (columns < self._width)
                        rows, columns = rows[on], columns[on]
                    picture[rows, columns] = ink

    def adopt(self, previous: "NoteStaff") -> None:
        self.notes.extend(previous.notes)


class NotesPresentation:
    """One grid or staff: its hearing, its colors, and the picture it last made."""

    def __init__(
        self,
        settings: Mapping[str, Any],
        theme: Any,
        feed: ThemeFeed,
        *,
        width: int,
        height: int,
        clock: Callable[[], float],
        sample_rate: int,
        at_bottom: bool = False,
    ) -> None:
        self.feed = feed
        self._theme = theme
        self._clock = clock
        on_staff = settings["display"] == STAFF
        self.shown = (NoteStaff if on_staff else NoteGrid)(settings, width, height)
        self._count = KEYS if on_staff else NOTE_COUNT
        self.hits = LevelHits(
            self._count, settings["jump_db"], settings["noise_floor_dbfs"],
            int(settings["note_window"]) / sample_rate,
            strong_db=NOTE_STRONG_DB, near_db=NEAR_LOUDEST_DB,
        )
        self._last: float | None = None
        self.picture = np.zeros((height, width, 3), np.uint8)
        self._painter = PicturePainter(at_bottom)
        self._changed = True

    def color_of(self, note: int, height: float) -> Any:
        return self._theme.get_color(height, _PLACES[note])

    def prepare(self, result: np.ndarray) -> None:
        # Behind a part of the sound comes the whole one, for the bars' auto level (ADR-0024).
        levels = result[:self._count].tolist()
        now = self._clock()
        gap = None if self._last is None else now - self._last
        self._last = now
        self.feed.update(now)
        if gap is None or not 0.0 <= gap <= MAX_FRAME_SECONDS:
            # Hidden till now, or held up: what sounds already isn't a hit.
            self.hits.settle(levels)
        else:
            for which, strength in self.hits.hear(levels, gap):
                self.shown.hit(
                    which, strength, self.color_of(which % NOTE_COUNT, TOP_HEIGHT), now)
        if self.shown.step(max(0.0, gap or 0.0), now, self.color_of):
            self._changed = True

    def draw(self, canvas: Any) -> None:
        if self._changed:
            self._changed = False
            self.shown.paint(self.picture)
            self._painter.take(self.picture)
        self._painter.draw(canvas)

    def adopt_state(self, previous: object) -> None:
        """Keep a surviving layer's lit notes and its sense of the music (D-007)."""
        if not isinstance(previous, NotesPresentation):
            return
        self.feed.adopt(previous.feed)
        if type(self.shown) is type(previous.shown):
            self.hits.adopt(previous.hits)
            self.shown.adopt(previous.shown)
            self._last = previous._last
        # Else the first frame takes what sounds as usual, as after a pause.


def _bars_settings(settings: Mapping[str, Any]) -> dict[str, object]:
    """A bars layer's complete settings that draw these notes."""
    defaults = {
        field["name"]: copy.deepcopy(field["default"])
        for field in current_bars_settings_descriptor()["fields"]  # type: ignore[attr-defined]
    }
    return {**defaults, **{name: settings[name] for name in _BARS_SETTINGS}}


def _build_notes(context: LayerBuildContext) -> LayerTypeRuntime:
    registry, audio = context.analyzer_registry, context.settings.audio
    visible = [layer.layer_id for layer in context.graph.layers if layer.visible]

    def settings_of(definition: Any) -> dict[str, Any]:
        return normalize_notes_settings(
            thaw_settings(definition.settings), context.graph.output_backend)

    def factory(definition: Any, _analyzer: Any, _output_backend: str) -> LayerRuntimeComponents:
        settings = settings_of(definition)
        if settings["display"] == BARS:
            return direct_bars(
                bars_presentation(context, definition, _bars_settings(settings), ParticlePool()),
                context.height)
        theme = context.theme_feeds.theme(settings["theme"], settings["brightness"])
        try:
            feed = context.theme_feeds.feed(definition, (theme,), (settings["theme"],))
        except ValueError as exc:
            raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc
        presentation = NotesPresentation(
            settings,
            theme,
            feed,
            width=context.width,
            height=context.height,
            clock=context.clock,
            sample_rate=registry.resolve(definition.analyzer).sample_rate,
            at_bottom=visible[:1] == [definition.layer_id],
        )
        return LayerRuntimeComponents(
            presentation_state=presentation,
            prepare=presentation.prepare,
            draw=presentation.draw,
            smoothed_bars=None,
        )

    def reading(definition: Any) -> Any:
        settings = settings_of(definition)
        display = settings["display"]
        try:
            analysis = layer_analysis({
                "analysis_method": "overlapping",
                "analysis_window": settings["note_window"],
                "sound_part": settings["sound_part"],
                "sound_part_strength": settings["sound_part_strength"],
            }, audio)
            return registry.resolve_projection(
                definition.analyzer,
                {
                    **_READING,
                    "frequency_scale": FREQUENCY_SCALE_KEYS if display == STAFF else FREQUENCY_SCALE_NOTES,
                    **{name: settings[name] for name in ("min_freq", "max_freq", "noise_floor_dbfs")},
                },
                analysis,
                visible=definition.visible,
                columns={GRID: NOTE_COUNT, STAFF: KEYS, BARS: None}[display],
            )
        except ValueError as exc:
            raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc

    return LayerTypeRuntime(factory=factory, resolve_analyzer=reading)


NOTES = LayerType(
    layer_type=NOTES_LAYER_TYPE,
    label="Notes",
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=notes_settings_descriptor,
    normalize=normalize_notes_settings,
    build=_build_notes,
)


def default_notes_settings() -> dict[str, object]:
    return {field["name"]: copy.deepcopy(field["default"]) for field in _FIELDS}


__all__ = [
    "NOTES",
    "NOTES_LAYER_TYPE",
    "NOTES_SETTING_NAMES",
    "NotesPresentation",
    "default_notes_settings",
    "normalize_notes_settings",
    "notes_settings_descriptor",
]
