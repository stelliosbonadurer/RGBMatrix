"""The ``music-automata`` layer type (music-automata M3).

Three Brian's Brain colonies, bass, mid, and treble, each its own wrapping board and
clock, drawn in its own color (D-001, D-002). The layer reads the ``music-signals``
vector through :data:`SIGNAL_LAYOUT` with fixed routes from the prototype's
``run.py``: a band's level sets its colony's speed and a gentle trickle of spawns,
and each new onset of the band spawns a burst (D-005).

A birth (off with exactly two firing neighbors) inherits its largest firing parent's
life minus one, and happens only while that is above zero, so a colony dies out a
known number of generations after spawning stops (D-004). Speed is generations per
second of real elapsed time with a floor of the speed minimum, so silence clears the
board instead of freezing it.

The step and the compose into the RGB buffer reuse buffers made once (as the
Cellular Automata engine). Named allocations: each spawn's 16 random pattern values,
and per drawn frame the lit pixels' index arrays and their Python lists.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any, Callable

import numpy as np  # type: ignore

from core.layer_plan import (
    LayerBuildContext,
    LayerRuntimeComponents,
    LayerSettingsError,
    LayerType,
    LayerTypeRuntime,
)
from core.music_signals import (
    MUSIC_SIGNALS_ANALYZER_TYPE,
    SIGNAL_LAYOUT,
)
from core.output import DIRECT_OUTPUT_PATH
from core.runtime_graph import thaw_settings


MUSIC_AUTOMATA_LAYER_TYPE = "music-automata"
COLONY_NAMES: tuple[str, ...] = ("bass", "mid", "treble")

# Named colors (D-017). The first three defaults are the prototype's.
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
DEFAULT_COLORS = {"bass": "orange", "mid": "green", "treble": "blue"}

SPEED_LIMITS = (1.0, 60.0)  # generations per second
LIFE_LIMITS = (2, 100)  # generations; at most 255 so a life fits one byte
BURST_LIMITS = (1, 20)  # clusters per onset
DEFAULT_SPEED = (8.0, 30.0)
DEFAULT_LIFE = (8, 36)
DEFAULT_BURST = (2, 8)

# Fixed routes (prototype run.py): trickle = 0.6 * level ** 2 clusters/s per unit
# of TRICKLE_RATE, bursts from at most 3 new onsets per frame.
TRICKLE_RATE = 6.0  # clusters per second at trickle input 1
TRICKLE_AMOUNT = 0.6
TRICKLE_CURVE = 2.0
MAX_BURSTS_PER_FRAME = 3
MAX_STEPS_PER_FRAME = 8
# A longer gap (a hidden layer shown again, a stall) counts as this much time.
MAX_FRAME_SECONDS = 0.25
CLUSTER = 4  # a spawn is a random 4x4 patch of firing and dying cells

# Drawing (D-019, the prototype's compose): firing cells at 0.35-1.0 of the color
# by remaining life, dying cells at 0.3 of that.
BRIGHT_FLOOR = 0.35
DYING_SCALE = 0.3

_ZERO = np.uint8(0)
_ONE = np.uint8(1)
_TWO = np.uint8(2)
_STATES = 3
_CAP = np.uint16(255)
_LIFE_SLOTS = 256


def _field_names(colony: str) -> tuple[str, ...]:
    return tuple(
        f"{colony}_{name}"
        for name in (
            "color", "speed_min", "speed_max", "life_min", "life_max",
            "burst_min", "burst_max",
        )
    )


MUSIC_AUTOMATA_SETTING_NAMES = frozenset(
    name for colony in COLONY_NAMES for name in _field_names(colony)
)


def music_automata_settings_descriptor() -> dict[str, object]:
    """One group per colony, seven fields each (D-017, D-018)."""

    groups = [{"id": colony, "label": colony.capitalize()} for colony in COLONY_NAMES]
    fields: list[dict[str, object]] = []
    for colony in COLONY_NAMES:
        label = colony.capitalize()
        fields.extend([
            {"name": f"{colony}_color", "label": "Color", "group": colony,
             "type": "choice", "choices": list(COLORS), "default": DEFAULT_COLORS[colony],
             "help": f"Color of the {colony} colony. Where colonies overlap their colors add."},
            {"name": f"{colony}_speed_min", "label": "Speed when quiet (gen/s)",
             "group": colony, "type": "number",
             "min": SPEED_LIMITS[0], "max": SPEED_LIMITS[1], "default": DEFAULT_SPEED[0],
             "help": f"Generations per second while the {colony} level is zero. Above zero, so silence clears the colony."},
            {"name": f"{colony}_speed_max", "label": "Speed when loud (gen/s)",
             "group": colony, "type": "number",
             "min": SPEED_LIMITS[0], "max": SPEED_LIMITS[1], "default": DEFAULT_SPEED[1],
             "help": f"Generations per second at full {colony} level. At least the quiet speed."},
            {"name": f"{colony}_life_min", "label": "Life of a weak spawn",
             "group": colony, "type": "integer",
             "min": LIFE_LIMITS[0], "max": LIFE_LIMITS[1], "default": DEFAULT_LIFE[0],
             "help": "Generations a spawn from the weakest hit can spread for; each generation of children lives one less."},
            {"name": f"{colony}_life_max", "label": "Life of a strong spawn",
             "group": colony, "type": "integer",
             "min": LIFE_LIMITS[0], "max": LIFE_LIMITS[1], "default": DEFAULT_LIFE[1],
             "help": "Generations a spawn from the strongest hit can spread for. At least the weak spawn's life."},
            {"name": f"{colony}_burst_min", "label": "Clusters per weak hit",
             "group": colony, "type": "integer",
             "min": BURST_LIMITS[0], "max": BURST_LIMITS[1], "default": DEFAULT_BURST[0],
             "help": f"How many 4x4 clusters the weakest {label.lower()} hit spawns."},
            {"name": f"{colony}_burst_max", "label": "Clusters per strong hit",
             "group": colony, "type": "integer",
             "min": BURST_LIMITS[0], "max": BURST_LIMITS[1], "default": DEFAULT_BURST[1],
             "help": f"How many 4x4 clusters the strongest {label.lower()} hit spawns. At least the weak hit's count."},
        ])
    return {"groups": groups, "fields": fields}


def _number(value: object, name: str, limits: tuple[float, float], integer: bool) -> Any:
    valid = isinstance(value, int) if integer else isinstance(value, (int, float))
    number = math.nan
    if valid and not isinstance(value, bool):
        try:
            number = float(value)  # type: ignore[arg-type]
        except OverflowError:
            number = math.nan
    if not math.isfinite(number) or not limits[0] <= number <= limits[1]:
        kind = "an integer" if integer else "a number"
        raise LayerSettingsError(
            f"{name} must be {kind} between {limits[0]:g} and {limits[1]:g}",
            field=name,
        )
    return int(value) if integer else number  # type: ignore[arg-type]


def normalize_music_automata_settings(
    value: Mapping[str, object],
    output_backend: str,
) -> dict[str, object]:
    """Validate one complete music-automata settings object."""

    del output_backend  # the type lists only direct (D-008)
    if not isinstance(value, Mapping):
        raise LayerSettingsError("settings must be an object")
    fields = set(value)
    missing = MUSIC_AUTOMATA_SETTING_NAMES - fields
    extra = fields - MUSIC_AUTOMATA_SETTING_NAMES
    if missing or extra:
        detail = []
        if missing:
            detail.append(f"missing {sorted(missing)!r}")
        if extra:
            detail.append(f"unknown {sorted(extra)!r}")
        raise LayerSettingsError("settings fields are invalid: " + "; ".join(detail))

    normalized: dict[str, object] = {}
    for colony in COLONY_NAMES:
        color_name = f"{colony}_color"
        color = value[color_name]
        if not isinstance(color, str) or color not in COLORS:
            raise LayerSettingsError(f"{color_name} is not a known color", field=color_name)
        normalized[color_name] = color
        for kind, limits, integer in (
            ("speed", SPEED_LIMITS, False),
            ("life", LIFE_LIMITS, True),
            ("burst", BURST_LIMITS, True),
        ):
            low_name, high_name = f"{colony}_{kind}_min", f"{colony}_{kind}_max"
            low = _number(value[low_name], low_name, limits, integer)
            high = _number(value[high_name], high_name, limits, integer)
            if high < low:
                raise LayerSettingsError(
                    f"{high_name} must be at least {low_name}", field=high_name
                )
            normalized[low_name] = low
            normalized[high_name] = high
    return normalized


def _unit(value: object) -> float:
    """A signal value clamped to 0-1; anything non-finite reads as 0."""
    number = float(value)  # type: ignore[arg-type]
    return min(max(number, 0.0), 1.0) if math.isfinite(number) else 0.0


def _lerp(low: float, high: float, x: float) -> float:
    return low + (high - low) * x


class Colony:
    """One wrapping Brian's Brain board with lifetimes and its own clock.

    States: 0 off, 1 firing, 2 dying; a cell's life (uint8) is what remains, and a
    dying cell keeps it for drawing. As the Cellular Automata engine, every array
    the step touches is a contiguous run over rows of ``width + 2`` cells: the board
    plus two spare columns that stay off, so neighbors are flat slices of one padded
    buffer and NumPy needs no iteration buffers. ``state`` and ``life`` are the
    (height, width) board views.
    """

    __slots__ = (
        "burst_span", "color", "credit", "height", "life", "life_span", "rng",
        "speed", "speed_input", "state", "steps", "table", "trickle_input", "width",
        "_birth", "_birth_flags", "_count", "_fire", "_fire_center", "_fire_flags",
        "_fire_padded", "_fire_views", "_index", "_life_cells", "_life_center",
        "_life_index", "_life_padded", "_life_rows", "_life_views", "_off", "_parent",
        "_ready", "_row", "_state_cells", "_state_rows",
    )

    def __init__(
        self,
        color: tuple[int, int, int],
        *,
        width: int = 64,
        height: int = 64,
        speed: tuple[float, float] = DEFAULT_SPEED,
        life: tuple[int, int] = DEFAULT_LIFE,
        burst: tuple[int, int] = DEFAULT_BURST,
        rng: np.random.Generator | None = None,
    ) -> None:
        self.width, self.height = width, height
        self.color = color
        self.speed, self.life_span, self.burst_span = speed, life, burst
        self.rng = rng if rng is not None else np.random.default_rng()
        self.speed_input = 0.0
        self.trickle_input = 0.0
        self.credit = 0.0
        self.steps = 0
        row = width + 2
        cells = height * row
        first = row + 1  # flat position of cell (0, 0) in a padded buffer
        self._row = row
        self._state_cells = np.zeros(cells, np.uint8)
        self._life_cells = np.zeros(cells, np.uint8)
        self._state_rows = self._state_cells.reshape(height, row)
        self._life_rows = self._life_cells.reshape(height, row)
        self.state = self._state_rows[:, :width]
        self.life = self._life_rows[:, :width]
        # Padded firing mask and firing lives with a wrapped one-cell border; two
        # spare cells keep the last neighbor slice in bounds.
        size = (height + 2) * row + 2
        self._fire = np.zeros(size, np.uint8)
        life_pad = np.zeros(size, np.uint8)
        self._fire_padded = self._fire[: (height + 2) * row].reshape(height + 2, row)
        self._life_padded = life_pad[: (height + 2) * row].reshape(height + 2, row)
        self._fire_center = self._fire[first:first + cells]
        self._fire_flags = self._fire_center.view(np.bool_)
        self._life_center = life_pad[first:first + cells]
        offsets = [dy * row + dx for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
        self._fire_views = tuple(self._fire[first + o:first + o + cells] for o in offsets)
        self._life_views = tuple(life_pad[first + o:first + o + cells] for o in offsets)
        self._count = np.zeros(cells, np.uint8)
        self._parent = np.zeros(cells, np.uint8)
        self._off = np.zeros(cells, np.bool_)
        self._ready = np.zeros(cells, np.bool_)
        self._birth = np.zeros(cells, np.uint8)
        self._birth_flags = self._birth.view(np.bool_)
        self._index = np.zeros(cells, np.intp)
        self._life_index = np.zeros(cells, np.intp)
        self.table = self._color_table()

    @property
    def cells(self) -> int:
        """Length of the flat buffers: ``height * (width + 2)``."""
        return self._state_cells.size

    @property
    def row(self) -> int:
        return self._row

    def _color_table(self) -> np.ndarray:
        """RGB (uint16) by ``state * 256 + life``: the prototype's compose weights."""
        life = np.arange(_LIFE_SLOTS, dtype=np.float64)
        bright = BRIGHT_FLOOR + (1.0 - BRIGHT_FLOOR) * np.clip(life / self.life_span[1], 0.0, 1.0)
        weight = np.zeros((_STATES, _LIFE_SLOTS))
        weight[1] = bright
        weight[2] = DYING_SCALE * bright
        rgb = np.rint(weight.reshape(-1, 1) * np.array(self.color, np.float64))
        return np.clip(rgb, 0, 255).astype(np.uint16)

    def rate(self) -> float:
        return _lerp(self.speed[0], self.speed[1], self.speed_input)

    def advance(self, seconds: float) -> int:
        """Trickle spawns, then the generations ``seconds`` of real time earned."""
        self.credit += seconds * self.rate()
        steps = min(int(self.credit), MAX_STEPS_PER_FRAME)
        self.credit = min(self.credit - steps, 1.0)
        if self.trickle_input > 0.0:
            for _ in range(int(self.rng.poisson(TRICKLE_RATE * self.trickle_input * seconds))):
                self.cluster(0.5 * self.trickle_input)
        for _ in range(steps):
            self.step()
        return steps

    @staticmethod
    def _wrap(padded: np.ndarray) -> None:
        padded[0, 1:-1] = padded[-2, 1:-1]
        padded[-1, 1:-1] = padded[1, 1:-1]
        padded[:, 0] = padded[:, -2]
        padded[:, -1] = padded[:, 1]

    def step(self) -> None:
        """One generation, in the buffers made at construction."""
        state, life = self._state_cells, self._life_cells
        # Firing mask and firing cells' lives, then the wrapped border (the spare
        # columns land on border cells, which the wrap overwrites).
        np.equal(state, _ONE, out=self._fire_flags)
        np.multiply(life, self._fire_center, out=self._life_center)
        self._wrap(self._fire_padded)
        self._wrap(self._life_padded)
        count, parent = self._count, self._parent
        views = self._fire_views
        np.add(views[0], views[1], out=count)
        for view in views[2:]:
            np.add(count, view, out=count)
        lives = self._life_views
        np.maximum(lives[0], lives[1], out=parent)
        for view in lives[2:]:
            np.maximum(parent, view, out=parent)
        # Birth: off, exactly two firing neighbors, and the parent's life above 1.
        np.equal(state, _ZERO, out=self._off)
        np.equal(count, _TWO, out=self._ready)
        np.logical_and(self._off, self._ready, out=self._off)
        np.greater(parent, _ONE, out=self._ready)
        np.logical_and(self._off, self._ready, out=self._birth_flags)
        # Firing cells now die and keep their life; dying cells go off.
        np.multiply(life, self._fire_center, out=life)
        np.subtract(parent, _ONE, out=parent)
        np.copyto(life, parent, where=self._birth_flags)
        np.multiply(self._fire_center, _TWO, out=state)
        np.add(state, self._birth, out=state)
        # The spare columns stay off.
        self._state_rows[:, self.width:] = 0
        self._life_rows[:, self.width:] = 0
        self.steps += 1

    def burst(self, strength: float) -> None:
        for _ in range(max(1, round(_lerp(self.burst_span[0], self.burst_span[1], strength)))):
            self.cluster(strength)

    def cluster(self, strength: float) -> None:
        """A random 4x4 patch of firing and dying cells at a random place."""
        life = round(_lerp(self.life_span[0], self.life_span[1], min(max(strength, 0.0), 1.0)))
        y0 = int(self.rng.integers(self.height))
        x0 = int(self.rng.integers(self.width))
        pattern = self.rng.integers(0, _STATES, CLUSTER * CLUSTER).tolist()
        state, cells = self.state, self.life
        for k, value in enumerate(pattern):
            if value:
                y = (y0 + k // CLUSTER) % self.height
                x = (x0 + k % CLUSTER) % self.width
                state[y, x] = value
                cells[y, x] = life

    def add_colors(self, out: np.ndarray, scratch: np.ndarray) -> None:
        """Add this colony's colors into ``out`` (``cells`` x 3, uint16)."""
        index = self._index
        np.copyto(index, self._state_cells)
        np.multiply(index, _LIFE_SLOTS, out=index)
        np.copyto(self._life_index, self._life_cells)
        np.add(index, self._life_index, out=index)
        np.take(self.table, index, axis=0, out=scratch, mode="clip")
        np.add(out, scratch, out=out)

    def lit(self) -> int:
        return int(np.count_nonzero(self._state_cells))

    def adopt(self, previous: "Colony") -> None:
        """Keep a surviving layer's board, clock, and inputs (same size only)."""
        if previous.state.shape != self.state.shape:
            return
        np.copyto(self._state_cells, previous._state_cells)
        np.copyto(self._life_cells, previous._life_cells)
        self.credit = previous.credit
        self.steps = previous.steps
        self.speed_input = previous.speed_input
        self.trickle_input = previous.trickle_input


class MusicAutomataPresentation:
    """One layer's colonies, signal readers, and RGB buffer.

    ``prepare`` (render thread, under the analyzer lease) applies the routes from
    the newest vector and advances each colony by real elapsed time; ``draw`` sets
    the lit pixels of the composed colors (D-019).
    """

    __slots__ = (
        "clock", "colonies", "height", "last_time", "rgb", "scratch", "seen",
        "width", "_events", "_levels", "_lit",
    )

    def __init__(
        self,
        settings: Mapping[str, object],
        *,
        width: int = 64,
        height: int = 64,
        clock: Callable[[], float],
        seed: int | None = None,
    ) -> None:
        self.width, self.height = width, height
        self.clock = clock
        rng = np.random.default_rng(seed)
        self.colonies = tuple(
            Colony(
                COLORS[settings[f"{name}_color"]],  # type: ignore[index]
                width=width,
                height=height,
                speed=(settings[f"{name}_speed_min"], settings[f"{name}_speed_max"]),  # type: ignore[arg-type]
                life=(settings[f"{name}_life_min"], settings[f"{name}_life_max"]),  # type: ignore[arg-type]
                burst=(settings[f"{name}_burst_min"], settings[f"{name}_burst_max"]),  # type: ignore[arg-type]
                rng=np.random.default_rng(rng.integers(2**63)),
            )
            for name in COLONY_NAMES
        )
        self._levels = tuple(SIGNAL_LAYOUT[f"{name}.level"][0] for name in COLONY_NAMES)
        self._events = tuple(SIGNAL_LAYOUT[f"{name}.onset"] for name in COLONY_NAMES)
        # Each band's (count, strength sum) at the last read; None until the first.
        self.seen: list[tuple[float, float] | None] = [None] * len(COLONY_NAMES)
        self.last_time: float | None = None
        # Composed colors in the colonies' row layout (``width + 2`` per row; the
        # spare columns stay black).
        cells = self.colonies[0].cells
        self.rgb = np.zeros((cells, 3), np.uint16)
        self.scratch = np.zeros((cells, 3), np.uint16)
        self._lit = np.zeros(cells, np.bool_)

    def prepare(self, result: Any) -> None:
        now = self.clock()
        gap = None if self.last_time is None else now - self.last_time
        self.last_time = now
        seconds = 0.0 if gap is None else min(max(gap, 0.0), MAX_FRAME_SECONDS)
        # After a longer gap (a hidden layer shown again, a stall) the onsets since
        # the last read are old: take the totals without bursting.
        stale = gap is None or gap > MAX_FRAME_SECONDS
        for slot, colony in enumerate(self.colonies):
            level = _unit(result[self._levels[slot]])
            colony.speed_input = level
            colony.trickle_input = min(TRICKLE_AMOUNT * level ** TRICKLE_CURVE, 1.0)
            count_index, strength_index = self._events[slot]
            count = float(result[count_index])
            total = float(result[strength_index])
            if math.isfinite(count) and math.isfinite(total):
                before = self.seen[slot]
                self.seen[slot] = (count, total)
                new = 0 if before is None or stale else int(round(count - before[0]))
                if new > 0:
                    strength = _unit((total - before[1]) / new)  # type: ignore[index]
                    for _ in range(min(new, MAX_BURSTS_PER_FRAME)):
                        colony.burst(strength)
            colony.advance(seconds)

    def compose(self) -> np.ndarray:
        """The colonies' summed colors, capped at 255, in the fixed buffer; returns
        the (height, width, 3) view."""
        rgb = self.rgb
        rgb.fill(0)
        for colony in self.colonies:
            colony.add_colors(rgb, self.scratch)
        np.minimum(rgb, _CAP, out=rgb)
        return rgb.reshape(self.height, -1, 3)[:, : self.width]

    def draw(self, canvas: Any) -> None:
        self.compose()
        rgb = self.rgb
        np.any(rgb, axis=1, out=self._lit)
        # Named per-frame allocations: the lit positions, their colors, and lists.
        flat = np.flatnonzero(self._lit)
        row = self.width + 2
        set_pixel = canvas.SetPixel
        for position, (red, green, blue) in zip(flat.tolist(), rgb[flat].tolist()):
            y, x = divmod(position, row)
            set_pixel(x, y, red, green, blue)

    def lit(self) -> int:
        """Lit panel pixels (any colony)."""
        self.compose()
        return int(np.count_nonzero(np.any(self.rgb, axis=1)))

    def adopt_state(self, previous: object) -> None:
        """Keep a surviving layer's boards, clocks, and event counts (D-007)."""
        if not isinstance(previous, MusicAutomataPresentation):
            return
        for colony, old in zip(self.colonies, previous.colonies):
            colony.adopt(old)
        self.seen = list(previous.seen)
        self.last_time = previous.last_time


def _build_music_automata(context: LayerBuildContext) -> LayerTypeRuntime:
    registry = context.analyzer_registry
    width, height, clock = context.width, context.height, context.clock

    def factory(definition, _analyzer, output_backend):
        normalized = normalize_music_automata_settings(
            thaw_settings(definition.settings), output_backend
        )
        presentation = MusicAutomataPresentation(
            normalized, width=width, height=height, clock=clock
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


MUSIC_AUTOMATA = LayerType(
    layer_type=MUSIC_AUTOMATA_LAYER_TYPE,
    analyzer_types=frozenset({MUSIC_SIGNALS_ANALYZER_TYPE}),
    output_backends=frozenset({DIRECT_OUTPUT_PATH}),
    descriptor=music_automata_settings_descriptor,
    normalize=normalize_music_automata_settings,
    build=_build_music_automata,
)


def default_music_automata_settings() -> dict[str, object]:
    return {
        field["name"]: field["default"]  # type: ignore[index]
        for field in music_automata_settings_descriptor()["fields"]  # type: ignore[union-attr]
    }


__all__ = [
    "COLONY_NAMES",
    "COLORS",
    "Colony",
    "MUSIC_AUTOMATA",
    "MUSIC_AUTOMATA_LAYER_TYPE",
    "MUSIC_AUTOMATA_SETTING_NAMES",
    "MusicAutomataPresentation",
    "default_music_automata_settings",
    "music_automata_settings_descriptor",
    "normalize_music_automata_settings",
]
