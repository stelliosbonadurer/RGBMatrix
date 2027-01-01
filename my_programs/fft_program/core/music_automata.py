"""The ``music-automata`` layer type: factions of cells that the notes feed (ADR-0025).

The 12 notes are shared out among one to six factions, each with a theme. When a note gets
suddenly louder (``core/note_hits.py``), its faction gets a patch of new cells. They live by
the Game of Life or Brian's Brain on one board (``core/faction_board.py``), where a child
takes the color of one of its parents by chance. A cell shows its faction's theme: the top of
it when new, down to the foot of it as it runs out of time.

Each frame ``prepare`` feeds the themes, reads 12 numbers, and adds up the time; only a
generation or a change of colors makes the picture again. Named allocations: those of the
board's step, and for each new picture its colors and its Pillow image, or its list of pixels
when other layers show below this one.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable

import numpy as np  # type: ignore

try:
    from PIL import Image
except ModuleNotFoundError:  # the browser demo has none
    Image = None  # type: ignore[assignment]

from core.analysis_plan import (
    FREQUENCY_SCALE_NOTES,
    NOISE_FLOOR_DBFS_DEFAULT,
    NOISE_FLOOR_DBFS_MAX,
    NOISE_FLOOR_DBFS_MIN,
)
from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.faction_board import (
    BRAIN,
    LIFE,
    MAX_FACTIONS,
    MAX_GENERATIONS,
    RULES,
    FactionBoard,
)
from core.layer_analysis import LAYER_ANALYSIS_FIELDS, LAYER_ANALYSIS_WINDOWS, layer_analysis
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
from core.note_hits import NoteHits
from core.notes import NOTE_COUNT, NOTE_NAMES
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings
from core.setting_checks import exact_fields, number_setting
from core.theme_feed import ThemeFeed
from themes import list_themes
from themes.parts import COLOR1, COLOR2, COLOR3


MUSIC_AUTOMATA_LAYER_TYPE = "music-automata"

DEFAULT_FACTIONS = 3
# Not Mood 4: it is Mood 3 until it is enabled.
DEFAULT_THEMES = (COLOR1, COLOR2, COLOR3, "warm", "forest", "blossom")
NOBODY = 0  # in note_factions: a note that feeds no faction
CELL_SIZES = ("1", "2", "4")  # panel pixels; all divide the panel
OWN_PLACE, ANYWHERE = "notes", "random"

MAX_STEPS_PER_FRAME = 8
# A longer gap (a hidden layer shown again, a stall) counts as this much time.
MAX_FRAME_SECONDS = 0.25
SMALLEST_SPAWN = 0.5  # the weakest hit's patch, as a part of the strongest one's
# The notes' own places: four across and three down, C at the top left.
_ACROSS, _DOWN = 4, 3
SCATTER = 0.3  # how far off its place a patch may land, as a part of the distance between two

SHADES = 32  # the colors of a cell from its last generation to new, without the flash
# Where in its theme a cell is: from the first height to the second over its time. A new one
# flashes at the top, no longer, as that is white in many themes: there all factions look alike.
OLD_HEIGHT, YOUNG_HEIGHT = 0.15, 0.75
FLASH_SECONDS = 0.15
DARKEST = 0.35  # how bright the last one is; the theme gets darker by itself too
DYING_BRIGHTNESS = 0.3
COLOR_SECONDS = 0.05  # moving themes are looked at this often
_BRIGHT_BY_STATE = np.array((0.0, 1.0, DYING_BRIGHTNESS))


# The place in the theme and the brightness of each shade, then those of the flash.
_AGES = tuple(
    (OLD_HEIGHT + (YOUNG_HEIGHT - OLD_HEIGHT) * part, DARKEST + (1.0 - DARKEST) * part)
    for part in np.linspace(0.0, 1.0, SHADES).tolist()
) + ((1.0, 1.0),)
# What the reading hears; the layer chooses its window and floor.
_READING = {
    "min_freq": 80.0, "max_freq": 2000.0, "aggregation": "mean",
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "frequency_scale": FREQUENCY_SCALE_NOTES,
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}


def even_notes(factions: int) -> list[int]:
    """The notes shared out in order, as evenly as they go: with three, C to D#, E to G, and
    G# to B. Every major key then has two or three of its seven notes in each."""
    return [1 + note * factions // NOTE_COUNT for note in range(NOTE_COUNT)]


def _theme_fields() -> list[dict[str, object]]:
    return [
        # No choice_metadata: the page reads the bars' Theme field's (docs/known-issues.md).
        {"name": f"faction_{number}_theme", "label": f"Faction {number}", "group": "factions",
         "type": "choice", "choices": list_themes(), "default": theme,
         **({} if number == 1 else
            {"shown_when": {"field": "factions", "values": list(range(number, MAX_FACTIONS + 1))}}),
         "help": "Its theme. New cells flash in the color at the top of it, and go down through it as they age."}
        for number, theme in enumerate(DEFAULT_THEMES, 1)
    ]


def _listening_fields() -> list[dict[str, object]]:
    part, strength = (dict(field, group="listening") for field in LAYER_ANALYSIS_FIELDS[:2])
    part["help"] = (
        "Which part of the music feeds the factions. A drum is every note at once, so it gives "
        "most of them new cells. The split is a good guess: some of the other part always gets "
        "through."
    )
    part["choice_help"] = {
        "everything": "the notes and the drums.",
        "drums": "kick, snare, cymbals, and other short hits. All factions grow together.",
        "held": "voices, bass, chords, and melodies. The drums hardly count.",
    }
    return [part, strength]


def music_automata_settings_descriptor() -> dict[str, object]:
    """The fields the page draws; a ``notes`` field shares out the notes."""

    return {
        "groups": [
            {"id": "factions", "label": "Factions"},
            {"id": "automaton", "label": "Automaton"},
            {"id": "spawns", "label": "New cells"},
            # Not "analysis": the page would take the bars' sections for it.
            {"id": "listening", "label": "Listening"},
        ],
        "fields": [
            {"name": "factions", "label": "Number of factions", "group": "factions",
             "type": "integer", "min": 1, "max": MAX_FACTIONS, "default": DEFAULT_FACTIONS,
             "help": "All of them live on one board. Where they meet, a new cell takes the color of one of its parents, by chance."},
            {"name": "note_factions", "label": "Notes", "group": "factions",
             "type": "notes", "notes": list(NOTE_NAMES), "count_field": "factions",
             "default": even_notes(DEFAULT_FACTIONS),
             "help": "Choose a faction, then tap its notes. Tap one again to take it out. When a note gets suddenly louder, its faction gets new cells."},
            *_theme_fields(),
            {"name": "rule", "label": "Rule", "group": "automaton",
             "type": "choice", "choices": list(RULES), "default": LIFE,
             "choice_labels": {LIFE: "Game of Life", BRAIN: "Brian's Brain"},
             "choice_help": {
                 LIFE: "a cell is born with three neighbors and lives on with two or three. It settles into small still and blinking shapes.",
                 BRAIN: "a cell is born with two neighbors, lives for one generation, and glows for one more. Always on the move.",
             },
             "help": "How the cells live."},
            {"name": "speed", "label": "Speed (generations/s)", "group": "automaton",
             "type": "number", "min": 1.0, "max": 60.0, "default": 12.0,
             "help": "How many generations pass in a second."},
            {"name": "life_seconds", "label": "Cells last (s)", "group": "automaton",
             "type": "number", "min": 0.5, "max": 60.0, "default": 6.0,
             "help": "How long new cells and their children last. They fade over this time, so the panel is dark this long after the music stops."},
            {"name": "cell_size", "label": "Cell size (pixels)", "group": "automaton",
             "type": "choice", "choices": list(CELL_SIZES), "default": "1",
             "help": "Smaller cells make a finer and busier board. Changing it starts an empty one."},
            {"name": "brightness", "label": "Layer brightness", "group": "automaton",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Dims the cells. The panel's LED brightness still applies on top."},
            {"name": "jump_db", "label": "Jump needed (dB)", "group": "spawns",
             "type": "number", "min": 1.0, "max": 24.0, "default": 6.0,
             "help": "How much louder than it usually is a note must get. Lower gives more new cells."},
            {"name": "spawn_size", "label": "Size (pixels)", "group": "spawns",
             "type": "number", "min": 3.0, "max": 32.0, "default": 14.0,
             "help": "How wide the patch of new cells of the biggest jump is. A small jump's is half as wide."},
            {"name": "place", "label": "Where", "group": "spawns",
             "type": "choice", "choices": [OWN_PLACE, ANYWHERE], "default": OWN_PLACE,
             "choice_labels": {OWN_PLACE: "Each note has its place", ANYWHERE: "Anywhere"},
             "help": "The notes' places go across the panel in rows of four, from C at the top left to B at the bottom right."},
            *_listening_fields(),
            {"name": "note_window", "label": "Window (samples)", "group": "listening",
             "type": "choice", "choices": list(LAYER_ANALYSIS_WINDOWS[-3:]), "default": "4096",
             "help": "Longer tells neighboring notes apart better, but hears a new one later: 2048 is the fastest, and mixes up low notes."},
            {"name": "noise_floor_dbfs", "label": "Noise floor (dBFS)", "group": "listening",
             "type": "number", "min": NOISE_FLOOR_DBFS_MIN, "max": NOISE_FLOOR_DBFS_MAX,
             "default": NOISE_FLOOR_DBFS_DEFAULT,
             "help": "Sound below this counts as silence. Raise it if cells appear in a quiet room."},
        ],
    }


_FIELDS: tuple[Mapping[str, Any], ...] = tuple(
    music_automata_settings_descriptor()["fields"]  # type: ignore[arg-type]
)
MUSIC_AUTOMATA_SETTING_NAMES = frozenset(field["name"] for field in _FIELDS)


def _notes_setting(value: object, name: str) -> list[int]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != NOTE_COUNT
        or any(
            isinstance(item, bool) or not isinstance(item, int)
            or not NOBODY <= item <= MAX_FACTIONS
            for item in value
        )
    ):
        raise LayerSettingsError(
            f"{name} must be {NOTE_COUNT} integers between {NOBODY} and {MAX_FACTIONS}",
            field=name,
        )
    return list(value)


def normalize_music_automata_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    """Validate one complete music-automata settings object against the descriptor."""

    del output_backend  # the type lists only direct
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    exact_fields(value, MUSIC_AUTOMATA_SETTING_NAMES)
    normalized: dict[str, object] = {}
    for field in _FIELDS:
        name, kind = field["name"], field["type"]
        item = value[name]
        if kind == "notes":
            item = _notes_setting(item, name)
        elif kind == "choice":
            # Custom themes join the list after this module is loaded.
            choices = list_themes() if name.endswith("_theme") else field["choices"]
            if not isinstance(item, str) or item not in choices:
                raise LayerSettingsError(f"{name} is not one of its choices", field=name)
        else:
            item = number_setting(
                value, name, field["min"], field["max"], integer=kind == "integer")
        normalized[name] = item
    return normalized


class MusicAutomataPresentation:
    """One layer's board, its hearing, its colors, and the picture it last made."""

    def __init__(
        self,
        settings: Mapping[str, Any],
        themes: tuple[Any, ...],
        feed: ThemeFeed,
        *,
        width: int,
        height: int,
        clock: Callable[[], float],
        sample_rate: int,
        at_bottom: bool = False,
        seed: int | None = None,
    ) -> None:
        self.factions = len(themes)
        self.feed = feed
        self._themes = themes
        self._clock = clock
        self._cell = cell = int(settings["cell_size"])
        self._at_bottom = at_bottom and Image is not None
        self.board = FactionBoard(
            width // cell, height // cell, settings["rule"], np.random.default_rng(seed))
        self._speed = settings["speed"]
        self._generations = min(
            MAX_GENERATIONS, max(2, round(settings["speed"] * settings["life_seconds"])))
        # A cell with more left than this is in its flash.
        self._flash_over = self._generations - max(1, round(settings["speed"] * FLASH_SECONDS))
        # Whose each note is, or None.
        self._faction_of = [
            number - 1 if NOBODY < number <= self.factions else None
            for number in settings["note_factions"]
        ]
        self.hits = NoteHits(
            settings["jump_db"], settings["noise_floor_dbfs"],
            int(settings["note_window"]) / sample_rate,
        )
        self._spawn_size = settings["spawn_size"] / cell
        self._own_places = settings["place"] == OWN_PLACE
        self._credit = 0.0  # part of the next generation
        self._last: float | None = None
        self._colors = np.zeros((MAX_FACTIONS, len(_AGES), 3))
        self._colors_due = -np.inf
        self._changed = True
        self._image: Any = None
        self._pixels: list[tuple[int, int, int, int, int]] = []

    # ---- Each frame --------------------------------------------------------------

    def prepare(self, result: np.ndarray) -> None:
        # Behind a part of the sound comes the whole one, for the bars' auto level (ADR-0024).
        levels = result[:NOTE_COUNT].tolist()
        now = self._clock()
        gap = None if self._last is None else now - self._last
        self._last = now
        self.feed.update(now)
        if now >= self._colors_due:
            self._colors_due = now + COLOR_SECONDS
            self._take_colors()
        if gap is None or not 0.0 <= gap <= MAX_FRAME_SECONDS:
            # Hidden till now, or held up: what sounds already isn't a hit.
            self.hits.settle(levels)
            seconds = 0.0 if gap is None else min(max(gap, 0.0), MAX_FRAME_SECONDS)
        else:
            seconds = gap
            for note, strength in self.hits.hear(levels, seconds):
                self.spawn(note, strength)
        self._credit += seconds * self._speed
        steps = min(int(self._credit), MAX_STEPS_PER_FRAME)
        self._credit = min(self._credit - steps, 1.0)
        for _ in range(steps):
            self.board.step()
        if steps:
            self._changed = True

    def spawn(self, note: int, strength: float) -> None:
        """New cells for the faction of ``note``, if it has one."""
        faction = self._faction_of[note]
        if faction is None:
            return
        board = self.board
        x, y = board.rng.random(2).tolist()
        if self._own_places:
            x = (note % _ACROSS + 0.5 + SCATTER * (2.0 * x - 1.0)) / _ACROSS
            y = (note // _ACROSS + 0.5 + SCATTER * (2.0 * y - 1.0)) / _DOWN
        size = self._spawn_size * (SMALLEST_SPAWN + (1.0 - SMALLEST_SPAWN) * strength)
        board.spawn(faction, x * board.width, y * board.height, size, self._generations)
        self._changed = True

    def _take_colors(self) -> None:
        """Each faction's shades, from its theme as it is now."""
        colors = np.zeros_like(self._colors)
        for faction, theme in enumerate(self._themes):
            across = theme.gradient_axis == "column"
            for index, (height, bright) in enumerate(_AGES):
                # A theme that goes across the panel ages along its width instead.
                color = theme.get_color(1.0, height) if across else theme.get_color(height, 0.5)
                colors[faction, index] = [part * bright for part in color]
        if not np.array_equal(colors, self._colors):
            self._colors = colors
            self._changed = True

    # ---- Drawing -----------------------------------------------------------------

    def picture(self) -> np.ndarray:
        """The board's colors, (height, width, 3) in cells."""
        board = self.board
        shade = board.left.astype(np.intp) * SHADES // (self._generations + 1)
        shade[board.left > self._flash_over] = SHADES
        colors = self._colors[board.faction, shade] * _BRIGHT_BY_STATE[board.state][:, :, None]
        return np.minimum(colors, 255.0).astype(np.uint8)

    def draw(self, canvas: Any) -> None:
        if self._changed:
            self._changed = False
            self._make_picture()
        if self._at_bottom:
            canvas.SetImage(self._image, 0, 0)
            return
        set_pixel = canvas.SetPixel
        for pixel in self._pixels:
            set_pixel(*pixel)

    def _make_picture(self) -> None:
        picture = self.picture()
        if self._cell > 1:
            picture = picture.repeat(self._cell, axis=0).repeat(self._cell, axis=1)
        if self._at_bottom:
            self._image = Image.fromarray(picture, "RGB")
            return
        # Only the lit ones, so the layers below show around them.
        rows, columns = np.nonzero(picture.any(axis=2))
        self._pixels = np.column_stack((columns, rows, picture[rows, columns])).tolist()

    def adopt_state(self, previous: object) -> None:
        """Keep a surviving layer's cells and its sense of the music (D-007)."""
        if not isinstance(previous, MusicAutomataPresentation):
            return
        self.feed.adopt(previous.feed)
        self.board.adopt(previous.board, self.factions)
        np.minimum(self.board.left, self._generations, out=self.board.left)
        self.hits.adopt(previous.hits)
        self._credit = previous._credit
        self._last = previous._last


def _build_music_automata(context: LayerBuildContext) -> LayerTypeRuntime:
    registry, feeds, audio = context.analyzer_registry, context.theme_feeds, context.settings.audio
    visible = [layer.layer_id for layer in context.graph.layers if layer.visible]

    def settings_of(definition: Any) -> dict[str, Any]:
        return normalize_music_automata_settings(
            thaw_settings(definition.settings), context.graph.output_backend)

    def factory(definition: Any, _analyzer: Any, _output_backend: str) -> LayerRuntimeComponents:
        settings = settings_of(definition)
        names = [settings[f"faction_{number + 1}_theme"] for number in range(settings["factions"])]
        themes = tuple(feeds.theme(name, settings["brightness"]) for name in names)
        # One entry for each faction there can be, so an edit finds the same ones.
        uses = (*themes, *(None,) * (MAX_FACTIONS - len(themes)))
        try:
            feed = feeds.feed(definition, uses, names)
        except ValueError as exc:
            raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc
        presentation = MusicAutomataPresentation(
            settings,
            themes,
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

    def notes_reading(definition: Any) -> Any:
        settings = settings_of(definition)
        try:
            analysis = layer_analysis({
                "analysis_method": "overlapping",
                "analysis_window": settings["note_window"],
                "sound_part": settings["sound_part"],
                "sound_part_strength": settings["sound_part_strength"],
            }, audio)
            return registry.resolve_projection(
                definition.analyzer,
                {**_READING, "noise_floor_dbfs": settings["noise_floor_dbfs"]},
                analysis,
                visible=definition.visible,
                columns=NOTE_COUNT,
            )
        except ValueError as exc:
            raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc

    return LayerTypeRuntime(factory=factory, resolve_analyzer=notes_reading)


MUSIC_AUTOMATA = LayerType(
    layer_type=MUSIC_AUTOMATA_LAYER_TYPE,
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=music_automata_settings_descriptor,
    normalize=normalize_music_automata_settings,
    build=_build_music_automata,
)


def default_music_automata_settings() -> dict[str, object]:
    return {
        field["name"]: list(field["default"]) if field["type"] == "notes" else field["default"]
        for field in _FIELDS
    }


__all__ = [
    "MUSIC_AUTOMATA",
    "MUSIC_AUTOMATA_LAYER_TYPE",
    "MUSIC_AUTOMATA_SETTING_NAMES",
    "MusicAutomataPresentation",
    "default_music_automata_settings",
    "even_notes",
    "music_automata_settings_descriptor",
    "normalize_music_automata_settings",
]
