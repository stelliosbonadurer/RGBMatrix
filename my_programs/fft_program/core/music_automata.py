"""The ``music-automata`` layer type: factions of cells that the music feeds (ADR-0025).

The 12 notes are shared out among one to six factions, or each faction has a range of
frequencies of its own (ADR-0026). Each has a theme. When a note or a range gets suddenly
louder (``core/level_hits.py``), its faction gets a patch of new cells, or what it has
saved up till then, as a burst of them (``core/burst_bank.py``, ADR-0027). They live by
the Game of Life or Brian's Brain on one board (``core/faction_board.py``), where a child
takes the color of one of its parents by chance. The generations come at a set speed or
with the beat (``core/beat_steps.py``, ADR-0028), and gravity can move the whole board down
like rain (ADR-0029). A cell shows its faction's theme: the top of
it when new, down to the foot of it as it runs out of time.

Each frame ``prepare`` feeds the themes, reads up to 12 numbers, and adds up the time; only a
generation or a change of colors makes the picture again. Named allocations: those of the
board's step, and for each new picture its colors and its Pillow image, or its list of pixels
when other layers show below this one.
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
import math
from typing import Any, Callable

import numpy as np  # type: ignore

try:
    from PIL import Image
except ModuleNotFoundError:  # the browser demo has none
    Image = None  # type: ignore[assignment]

from core.analysis_plan import (
    AGGREGATION_BAND_ENERGY,
    FREQUENCY_SCALE_DEFAULT,
    FREQUENCY_SCALE_NOTES,
    NOISE_FLOOR_DBFS_DEFAULT,
    NOISE_FLOOR_DBFS_MAX,
    NOISE_FLOOR_DBFS_MIN,
)
from core.analyzer_registry import STANDARD_ANALYZER_TYPE
from core.beat_steps import BeatSteps
from core.beat_tracker import BeatClock
from core.burst_bank import DRUM_JUMP_DB, BurstBank, DrumHits, drum_hits_for
from core.faction_board import (
    BRAIN,
    LIFE,
    MAX_FACTIONS,
    MAX_GENERATIONS,
    RULES,
    FactionBoard,
)
from core.layer_analysis import (
    LAYER_ANALYSIS_FIELDS, LAYER_ANALYSIS_WINDOWS, NOISE_FLOOR_FROM_FIELD, layer_analysis,
)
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
from core.level_hits import NEAR_LOUDEST_DB, NOTE_STRONG_DB, RANGE_STRONG_DB, LevelHits
from core.notes import NOTE_COUNT, NOTE_NAMES
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings
from core.setting_checks import exact_fields, number_setting
from core.theme_feed import ThemeFeed
from themes import list_themes
from themes.parts import COLOR1, COLOR2, COLOR3


MUSIC_AUTOMATA_LAYER_TYPE = "music-automata"

DEFAULT_FACTIONS = 3
# Not Color 4: it is Color 3 until it is enabled.
DEFAULT_THEMES = (COLOR1, COLOR2, COLOR3, "warm", "forest", "blossom")
NOBODY = 0  # in note_factions: a note that feeds no faction
CELL_SIZES = ("1", "2", "4")  # panel pixels; all divide the panel
OWN_PLACE, ALONG_TOP, ANYWHERE = "notes", "top", "random"
BY_NOTES, BY_RANGES = "notes", "ranges"
EVERY_HIT, IN_BURSTS = "hits", "bursts"
SET_SPEED, WITH_BEAT, RUSHED = "speed", "beat", "rush"
LOWEST_HZ, HIGHEST_HZ = 20.0, 20_000.0
# Where the factions' ranges meet when nobody has set them, for each number of factions.
# Three are bass, mid, and high.
RANGE_EDGES = (
    (50, 10_000),
    (50, 700, 10_000),
    (50, 250, 2000, 10_000),
    (50, 200, 800, 3000, 10_000),
    (50, 150, 400, 1200, 3500, 10_000),
    (50, 120, 300, 700, 1700, 4000, 10_000),
)

MAX_STEPS_PER_FRAME = 8
# The beat's length always wavers a little, and sometimes between two tempos. The cells' time is
# counted again once it has been off by more than this part for so long.
RATE_CHANGE, RATE_SECONDS = 0.1, 0.5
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
FADE_SECONDS = 6.0  # of cells that never die of age: then they stay as they are
COLOR_SECONDS = 0.05  # moving themes are looked at this often
_BRIGHT_BY_STATE = np.array((0.0, 1.0, DYING_BRIGHTNESS))


# The place in the theme and the brightness of each shade, then those of the flash.
_AGES = tuple(
    (OLD_HEIGHT + (YOUNG_HEIGHT - OLD_HEIGHT) * part, DARKEST + (1.0 - DARKEST) * part)
    for part in np.linspace(0.0, 1.0, SHADES).tolist()
) + ((1.0, 1.0),)
# What a reading hears; the layer chooses its window and floor, and its ranges.
_FLAT = {
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}
_NOTES_READING = {
    **_FLAT, "min_freq": 80.0, "max_freq": 2000.0, "aggregation": "mean",
    "frequency_scale": FREQUENCY_SCALE_NOTES,
}
_RANGES_READING = {
    **_FLAT, "aggregation": AGGREGATION_BAND_ENERGY, "frequency_scale": FREQUENCY_SCALE_DEFAULT,
}


def even_notes(factions: int) -> list[int]:
    """The notes shared out in order, as evenly as they go: with three, C to D#, E to G, and
    G# to B. Every major key then has two or three of its seven notes in each."""
    return [1 + note * factions // NOTE_COUNT for note in range(NOTE_COUNT)]


def even_ranges(factions: int) -> list[dict[str, float]]:
    """The ranges side by side over the whole sound, and a wide one for each faction that
    there isn't yet."""
    edges = RANGE_EDGES[factions - 1]
    sides = [*zip(edges, edges[1:]), *[RANGE_EDGES[0]] * (MAX_FACTIONS - factions)]
    return [{"low": float(low), "high": float(high)} for low, high in sides]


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
        "Which part of the music feeds the factions. A drum sounds in every note and in most "
        "ranges at once, so it gives most factions new cells. The split is a good guess: some of "
        "the other part always gets through."
    )
    part["choice_help"] = {
        "everything": "the notes and the drums.",
        "drums": "kick, snare, cymbals, and other short hits. All factions grow together.",
        "held": "voices, bass, chords, and melodies. The drums hardly count.",
    }
    return [part, strength]


def music_automata_settings_descriptor() -> dict[str, object]:
    """The fields the page draws; a ``notes`` field shares out the notes, and a ``ranges``
    one gives each faction its range. ``edges`` are ``RANGE_EDGES``, for its button."""

    by_notes = {"field": "based_on", "values": [BY_NOTES]}
    by_ranges = {"field": "based_on", "values": [BY_RANGES]}
    in_bursts = {"field": "spawning", "values": [IN_BURSTS]}
    at_hits = {"field": "spawning", "values": [EVERY_HIT]}
    on_beat = {"field": "pace", "values": [WITH_BEAT, RUSHED]}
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
            {"name": "based_on", "label": "Based on", "group": "factions",
             "type": "choice", "choices": [BY_NOTES, BY_RANGES], "default": BY_NOTES,
             "choice_labels": {BY_NOTES: "Notes", BY_RANGES: "Frequency ranges"},
             "choice_help": {
                 BY_NOTES: "the 12 notes, whatever the octave, are shared out among the factions.",
                 BY_RANGES: "each faction has a range of its own, such as bass, mid, and high.",
             },
             "help": "What gives the factions new cells."},
            {"name": "note_factions", "label": "Notes", "group": "factions",
             "type": "notes", "notes": list(NOTE_NAMES), "count_field": "factions",
             "default": even_notes(DEFAULT_FACTIONS), "shown_when": by_notes,
             "help": "Choose a faction, then tap its notes. Tap one again to take it out. When a note gets suddenly louder, its faction gets new cells."},
            {"name": "faction_ranges", "label": "Ranges (Hz)", "group": "factions",
             "type": "ranges", "min": LOWEST_HZ, "max": HIGHEST_HZ, "count_field": "factions",
             "default": even_ranges(DEFAULT_FACTIONS), "shown_when": by_ranges,
             "edges": [list(edges) for edges in RANGE_EDGES],
             "help": "When a range gets suddenly louder, its faction gets new cells. Ranges may overlap or leave gaps."},
            *_theme_fields(),
            {"name": "rule", "label": "Rule", "group": "automaton",
             "type": "choice", "choices": list(RULES), "default": LIFE,
             "choice_labels": {LIFE: "Game of Life", BRAIN: "Brian's Brain"},
             "choice_help": {
                 LIFE: "a cell is born with three neighbors and lives on with two or three. It settles into small still and blinking shapes.",
                 BRAIN: "a cell is born with two neighbors, lives for one generation, and glows for one more. Always on the move.",
             },
             "help": "How the cells live."},
            {"name": "pace", "label": "Generations come", "group": "automaton",
             "type": "choice", "choices": [SET_SPEED, WITH_BEAT, RUSHED], "default": SET_SPEED,
             "choice_labels": {
                 SET_SPEED: "At a set speed", WITH_BEAT: "With the beat", RUSHED: "In a rush on each beat"},
             "choice_help": {
                 SET_SPEED: "always as many in a second.",
                 WITH_BEAT: "spread evenly over each beat, so faster songs have faster cells.",
                 RUSHED: "all at once as the beat comes, and then the board holds still until the next one.",
             },
             "help": "When the cells take their next step. It takes 4 to 6 seconds of music to find the beat."},
            {"name": "beat_generations", "label": "Generations per beat", "group": "automaton",
             "type": "integer", "min": 1, "max": 16, "default": 4, "shown_when": on_beat,
             "help": "At 120 BPM, 4 make 8 a second. With few of them the beat is easier to see. If a song is taken for half or twice as fast as it is, change this to make up for it."},
            {"name": "speed", "label": "Speed (generations/s)", "group": "automaton",
             "type": "number", "min": 1.0, "max": 60.0, "default": 12.0,
             "help": "How many generations pass in a second. With the beat, this is the speed while no beat is known."},
            {"name": "life_seconds", "label": "Cells die after (s)", "group": "automaton",
             "type": "number", "min": 0.0, "max": 60.0, "default": 6.0,
             "help": "How old new cells get, counted together with their children. They fade over this time, so the panel is dark this long after the music stops. At 0 no cell dies of age, only by the rule: shapes that hold together stay until others run into them."},
            {"name": "gravity", "label": "Gravity (pixels/s)", "group": "automaton",
             "type": "number", "min": 0.0, "max": 60.0, "default": 0.0,
             "help": "How fast all cells fall, like rain. What reaches the bottom is gone. At 0 they stay where they are, and the board goes on from one edge to the other."},
            {"name": "cell_size", "label": "Cell size (pixels)", "group": "automaton",
             "type": "choice", "choices": list(CELL_SIZES), "default": "1",
             "help": "Smaller cells make a finer and busier board. Changing it starts an empty one."},
            {"name": "brightness", "label": "Layer brightness", "group": "automaton",
             "type": "number", "min": BRIGHTNESS_MIN, "max": BRIGHTNESS_MAX,
             "default": BRIGHTNESS_DEFAULT,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Dims the cells. The panel's LED brightness still applies on top."},
            {"name": "spawning", "label": "Spawning", "group": "spawns",
             "type": "choice", "choices": [EVERY_HIT, IN_BURSTS], "default": EVERY_HIT,
             "choice_labels": {EVERY_HIT: "Every hit", IN_BURSTS: "Save up and burst"},
             "choice_help": {
                 EVERY_HIT: "each note or range that gets suddenly louder gives new cells at once.",
                 IN_BURSTS: "a faction saves up while its part of the music is loud, and lets it all out at once. Quiet parts save up little or nothing.",
             },
             "help": "When new cells come."},
            {"name": "hit_patches", "label": "Patches per hit", "group": "spawns",
             "type": "integer", "min": 1, "max": 8, "default": 1, "shown_when": at_hits,
             "help": "How many patches of new cells each hit gives its faction. With several, every hit looks like a burst. Notes hit more often than ranges, so they need fewer."},
            {"name": "fill_seconds", "label": "Time to fill (s)", "group": "spawns",
             "type": "number", "min": 0.25, "max": 30.0, "default": 3.0, "shown_when": in_bursts,
             "help": "How long the loudest sound of the last minutes takes to fill a faction's bank. Quieter sound takes longer, and quiet sound empties it again."},
            {"name": "burst_from", "label": "Fullness needed", "group": "spawns",
             "type": "number", "min": 0.0, "max": 1.0, "default": 0.5, "shown_when": in_bursts,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "Nothing goes off before a bank is this full. Higher gives fewer and bigger bursts."},
            {"name": "burst_patches", "label": "Patches in a full burst", "group": "spawns",
             "type": "integer", "min": 1, "max": 16, "default": 8, "shown_when": in_bursts,
             "help": "How many patches of new cells a full bank gives. A half full one gives half as many."},
            {"name": "burst_on_drums", "label": "Drums set off all", "group": "spawns",
             "type": "boolean", "default": True, "shown_when": in_bursts,
             "help": "Once one faction is full enough, a kick or a snare sets them all off together, each with what it has saved."},
            {"name": "drum_jump_db", "label": "Drum jump needed (dB)", "group": "spawns",
             "type": "number", "min": 1.0, "max": 24.0, "default": DRUM_JUMP_DB,
             "shown_when": {"field": "burst_on_drums", "values": [True]},
             "help": "How much louder than it usually is a kick or a snare must get. Lower hears softer drums too, and more often takes another sound for one."},
            {"name": "burst_on_jump", "label": "Own jump sets it off", "group": "spawns",
             "type": "boolean", "default": True, "shown_when": in_bursts,
             "help": "A faction goes off when one of its notes, or its range, makes the jump below."},
            {"name": "burst_loudness", "label": "Loudness sets it off", "group": "spawns",
             "type": "number", "min": 0.0, "max": 1.0, "default": 0.0, "shown_when": in_bursts,
             "display": {"scale": 100, "unit": "%", "step": 5},
             "help": "A faction goes off when its part of the music gets this loud, 100 % being the loudest of the last minutes. At 0 loudness alone never does."},
            {"name": "jump_db", "label": "Jump needed (dB)", "group": "spawns",
             "type": "number", "min": 1.0, "max": 24.0, "default": 6.0, "shown_when": by_notes,
             "help": "How much louder than it usually is a note must get. Lower gives more new cells."},
            {"name": "range_jump_db", "label": "Jump needed (dB)", "group": "spawns",
             "type": "number", "min": 1.0, "max": 24.0, "default": 3.0, "shown_when": by_ranges,
             "help": "How much louder than it usually is a range must get. Lower gives more new cells. It is less than for notes, as more sounds at once in a range."},
            {"name": "spawn_size", "label": "Size (pixels)", "group": "spawns",
             "type": "number", "min": 3.0, "max": 32.0, "default": 14.0,
             "help": "How wide the patch of new cells of the biggest jump is. A small jump's is half as wide. In a burst all are this wide."},
            {"name": "place", "label": "Where", "group": "spawns",
             "type": "choice", "choices": [OWN_PLACE, ALONG_TOP, ANYWHERE], "default": OWN_PLACE,
             "choice_labels": {
                 OWN_PLACE: "Each has its place", ALONG_TOP: "Along the top", ANYWHERE: "Anywhere"},
             "choice_help": {
                 OWN_PLACE: "notes go across the panel in rows of four, from C at the top left to B at the bottom right. Ranges stand side by side, faction 1 at the left.",
                 ALONG_TOP: "notes stand side by side at the top, from C to B, and so do ranges. With gravity they rain down from there.",
                 ANYWHERE: "a new place each time.",
             },
             "help": "Where on the panel new cells come."},
            *_listening_fields(),
            {"name": "note_window", "label": "Window (samples)", "group": "listening",
             "type": "choice", "choices": list(LAYER_ANALYSIS_WINDOWS[-3:]), "default": "4096",
             "shown_when": by_notes,
             "help": "Longer tells neighboring notes apart better, but hears a new one later: 2048 is the fastest, and mixes up low notes."},
            {"name": "range_window", "label": "Window (samples)", "group": "listening",
             "type": "choice", "choices": list(LAYER_ANALYSIS_WINDOWS), "default": "2048",
             "shown_when": by_ranges,
             "help": "Shorter hears a hit sooner; longer keeps narrow low ranges apart better."},
            {**NOISE_FLOOR_FROM_FIELD, "group": "listening"},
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


def _ranges_setting(value: object, name: str) -> list[dict[str, float]]:
    """A list of a range for each faction there can be."""

    def refuse() -> LayerSettingsError:
        return LayerSettingsError(
            f"{name} must be {MAX_FACTIONS} ranges, each with a low and a higher high between "
            f"{LOWEST_HZ:g} and {HIGHEST_HZ:g}",
            field=name,
        )

    if not isinstance(value, (list, tuple)) or len(value) != MAX_FACTIONS:
        raise refuse()
    ranges = []
    for item in value:
        if not isinstance(item, Mapping) or set(item) != {"low", "high"}:
            raise refuse()
        try:
            low, high = (
                number_setting(item, end, LOWEST_HZ, HIGHEST_HZ) for end in ("low", "high"))
        except LayerSettingsError as exc:
            raise refuse() from exc
        if low >= high:
            raise refuse()
        ranges.append({"low": low, "high": high})
    return ranges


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
        elif kind == "ranges":
            item = _ranges_setting(item, name)
        elif kind == "choice":
            # Custom themes join the list after this module is loaded.
            choices = list_themes() if name.endswith("_theme") else field["choices"]
            if not isinstance(item, str) or item not in choices:
                raise LayerSettingsError(f"{name} is not one of its choices", field=name)
        elif kind == "boolean":
            if not isinstance(item, bool):
                raise LayerSettingsError(f"{name} must be true or false", field=name)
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
        drums: DrumHits | None = None,
        beats: BeatSteps | None = None,
        at_bottom: bool = False,
        seed: int | None = None,
    ) -> None:
        self.factions = len(themes)
        self.feed = feed
        self._themes = themes
        self._clock = clock
        self._cell = cell = int(settings["cell_size"])
        self._at_bottom = at_bottom and Image is not None
        self._speed = settings["speed"]
        self.beats = beats  # none: always at the set speed
        self._ages = settings["life_seconds"] > 0.0
        self._life_seconds = settings["life_seconds"] if self._ages else FADE_SECONDS
        self.board = FactionBoard(
            width // cell, height // cell, settings["rule"], np.random.default_rng(seed),
            falling=settings["gravity"] > 0.0)
        self._fall_speed = settings["gravity"] / cell  # rows a second
        self._fallen = 0.0  # part of the next row
        self._count_time(self._speed)
        self._by_notes = settings["based_on"] == BY_NOTES
        # Whose each level of the reading is, or None.
        self._faction_of: list[int | None] = [
            number - 1 if NOBODY < number <= self.factions else None
            for number in settings["note_factions"]
        ] if self._by_notes else list(range(self.factions))
        jump, window, strong, near = (
            (settings["jump_db"], settings["note_window"], NOTE_STRONG_DB, NEAR_LOUDEST_DB)
            if self._by_notes
            else (settings["range_jump_db"], settings["range_window"], RANGE_STRONG_DB, math.inf)
        )
        self.hits = LevelHits(
            len(self._faction_of), jump, settings["noise_floor_dbfs"],
            int(window) / sample_rate, strong_db=strong, near_db=near,
        )
        self._hit_patches = settings["hit_patches"]
        # Only for bursts. ``drums`` is what sets off all factions, if anything does.
        self.drums = drums
        self.bank = BurstBank(
            self.factions, settings["fill_seconds"], settings["noise_floor_dbfs"]
        ) if settings["spawning"] == IN_BURSTS else None
        self._burst_from, self._burst_patches = settings["burst_from"], settings["burst_patches"]
        self._burst_on_jump = settings["burst_on_jump"]
        self._burst_loudness = settings["burst_loudness"]
        self._members = [
            [which for which, owner in enumerate(self._faction_of) if owner == faction]
            for faction in range(self.factions)
        ]
        self._spawn_size = settings["spawn_size"] / cell
        self._place = settings["place"]
        self._credit = 0.0  # part of the next generation
        self._off_seconds = 0.0  # for how long the cells' time has been counted at another rate
        self._last: float | None = None
        self._colors = np.zeros((MAX_FACTIONS, len(_AGES), 3))
        self._colors_due = -np.inf
        self._changed = True
        self._image: Any = None
        self._pixels: list[tuple[int, int, int, int, int]] = []

    def _count_time(self, rate: float) -> None:
        """Count the cells' time in generations, of which there are now ``rate`` a second."""
        self._rate = rate
        self._generations = min(MAX_GENERATIONS, max(2, round(rate * self._life_seconds)))
        # A cell with more left than this is in its flash.
        self._flash_over = self._generations - max(1, round(rate * FLASH_SECONDS))
        # Only spawns flash, also when each child starts anew.
        self.board.forever = 0 if self._ages else max(1, self._flash_over)

    # ---- Each frame --------------------------------------------------------------

    def prepare(self, result: np.ndarray) -> None:
        # Behind a part of the sound comes the whole one, for the bars' auto level (ADR-0024).
        levels = result[:len(self._faction_of)].tolist()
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
            if self.drums is not None:
                self.drums.hear(None)
            seconds = 0.0 if gap is None else min(max(gap, 0.0), MAX_FRAME_SECONDS)
        else:
            seconds = gap
            hits = self.hits.hear(levels, seconds)
            if self.bank is not None:
                self._save_up(self.bank, levels, hits, seconds)
            else:
                for which, strength in hits:
                    self.hit(which, strength)
        steps = self._steps(now, seconds)
        for _ in range(steps):
            self.board.step()
        if steps:
            self._changed = True
        self._fallen += seconds * self._fall_speed
        rows = int(self._fallen)
        if rows:
            self._fallen -= rows
            self.board.fall(rows)
            self._changed = True

    def _steps(self, now: float, seconds: float) -> int:
        """How many generations come in this frame."""
        beats, rate = self.beats, self._speed
        due = 0 if beats is None else beats.take(now)
        if beats is not None and beats.follows:
            rate = beats.rate
        else:
            self._credit += seconds * self._speed
            due = int(self._credit)
            self._credit = min(self._credit - min(due, MAX_STEPS_PER_FRAME), 1.0)
        if abs(rate - self._rate) <= RATE_CHANGE * self._rate:
            self._off_seconds = 0.0
        else:
            self._off_seconds += seconds
            if self._off_seconds >= RATE_SECONDS:
                self._off_seconds = 0.0
                self._change_rate(rate)
        return min(due, MAX_STEPS_PER_FRAME)

    def _change_rate(self, rate: float) -> None:
        """Another tempo: the cells keep the part of their time that they have left."""
        before = self._generations
        self._count_time(rate)
        self.board.rescale(before, self._generations)
        self._changed = True

    def _save_up(
        self, bank: BurstBank, levels: list[float], hits: list[tuple[int, float]], seconds: float
    ) -> None:
        """Fill the banks, and empty those that are set off."""
        before = list(bank.loudness)
        bank.hear([
            math.sqrt(sum(levels[which] ** 2 for which in members)) for members in self._members
        ], seconds)
        # A drum sets off all of them as soon as one is full enough, so they fill up together.
        drum = self.drums is not None and self.drums.hear(seconds) and (
            max(bank.full) >= self._burst_from)
        jumped = {self._faction_of[which] for which, _strength in hits} if self._burst_on_jump else ()
        needed = self._burst_loudness
        for faction, full in enumerate(bank.full):
            loud = 0.0 < needed <= bank.loudness[faction] and before[faction] < needed
            ready = full >= self._burst_from and (loud or faction in jumped)
            if full > 0.0 and (drum or ready):
                self.burst(faction, bank.take(faction))

    def hit(self, which: int, strength: float) -> None:
        """A patch in the place of this note or range, and the others in its faction's."""
        self.spawn(which, strength)
        faction = self._faction_of[which]
        if faction is not None:
            self._scatter(faction, self._hit_patches - 1, strength)

    def burst(self, faction: int, full: float) -> None:
        """Patches in the places of a faction, as many as its bank was ``full``."""
        if self._members[faction]:
            self._scatter(faction, max(1, round(full * self._burst_patches)), 1.0)

    def _scatter(self, faction: int, patches: int, strength: float) -> None:
        members = self._members[faction]
        for _ in range(patches):
            self.spawn(members[int(self.board.rng.integers(len(members)))], strength)

    def spawn(self, which: int, strength: float) -> None:
        """New cells for the faction of this note or range, if it has one."""
        faction = self._faction_of[which]
        if faction is None:
            return
        board = self.board
        x, y = board.rng.random(2).tolist()
        size = self._spawn_size * (SMALLEST_SPAWN + (1.0 - SMALLEST_SPAWN) * strength)
        if self._place != ANYWHERE:
            in_rows = self._by_notes and self._place == OWN_PLACE
            across = _ACROSS if in_rows else len(self._faction_of)
            x = (which % across + 0.5 + SCATTER * (2.0 * x - 1.0)) / across
            if in_rows:  # a range has the whole height
                y = (which // across + 0.5 + SCATTER * (2.0 * y - 1.0)) / _DOWN
            elif self._place == ALONG_TOP:
                y = size / 2.0 / board.height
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
        if self.beats is not None and previous.beats is not None:
            self.beats.adopt(previous.beats)
            if self.beats.follows:
                self._count_time(self.beats.rate)
        np.minimum(self.board.left, self._generations, out=self.board.left)
        self._credit, self._fallen = previous._credit, previous._fallen
        if (previous._by_notes, len(previous._faction_of)) == (self._by_notes, len(self._faction_of)):
            self.hits.adopt(previous.hits)
            if self.bank is not None and previous.bank is not None and (
                    self.factions == previous.factions):
                self.bank.adopt(previous.bank)
            if self.drums is not None and previous.drums is not None:
                self.drums.adopt(previous.drums)
            self._last = previous._last
        # Else the first frame takes what sounds as usual, as after a pause.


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
        drums = beats = None
        if definition.visible and settings["pace"] != SET_SPEED:
            tracker = getattr(registry.resolve(definition.analyzer), "beats", None)
            if tracker is not None:  # some captures have none
                beats = BeatSteps(
                    BeatClock(tracker), settings["beat_generations"], settings["pace"] == RUSHED)
        try:
            feed = feeds.feed(definition, uses, names)
            if definition.visible and settings["spawning"] == IN_BURSTS and settings["burst_on_drums"]:
                drums = drum_hits_for(
                    registry, definition.analyzer, audio, settings["noise_floor_dbfs"],
                    definition.layer_id, settings["drum_jump_db"])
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
            drums=drums,
            beats=beats,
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
        by_notes = settings["based_on"] == BY_NOTES
        bands = () if by_notes else tuple(
            (item["low"], item["high"])
            for item in settings["faction_ranges"][:settings["factions"]])
        heard = _NOTES_READING if by_notes else {
            **_RANGES_READING,
            "min_freq": min(low for low, _high in bands),
            "max_freq": max(high for _low, high in bands),
        }
        try:
            analysis = layer_analysis({
                "analysis_method": "overlapping",
                "analysis_window": settings["note_window" if by_notes else "range_window"],
                "sound_part": settings["sound_part"],
                "sound_part_strength": settings["sound_part_strength"],
            }, audio)
            return registry.resolve_projection(
                definition.analyzer,
                {**heard, "noise_floor_dbfs": settings["noise_floor_dbfs"]},
                analysis,
                visible=definition.visible,
                columns=NOTE_COUNT if by_notes else len(bands),
                bands=bands,
            )
        except ValueError as exc:
            raise LayerPlanCompilationError(str(exc), layer_id=definition.layer_id) from exc

    return LayerTypeRuntime(factory=factory, resolve_analyzer=reading)


MUSIC_AUTOMATA = LayerType(
    layer_type=MUSIC_AUTOMATA_LAYER_TYPE,
    analyzer_types=frozenset({STANDARD_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=music_automata_settings_descriptor,
    normalize=normalize_music_automata_settings,
    build=_build_music_automata,
)


def default_music_automata_settings() -> dict[str, object]:
    return {field["name"]: copy.deepcopy(field["default"]) for field in _FIELDS}


__all__ = [
    "MUSIC_AUTOMATA",
    "MUSIC_AUTOMATA_LAYER_TYPE",
    "MUSIC_AUTOMATA_SETTING_NAMES",
    "MusicAutomataPresentation",
    "default_music_automata_settings",
    "even_notes",
    "even_ranges",
    "music_automata_settings_descriptor",
    "normalize_music_automata_settings",
]
