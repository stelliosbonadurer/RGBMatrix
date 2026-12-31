"""The display's shared colors, as themes a layer can pick: Color 1 to Color 4.

The display has one source, a theme (or a rotation through several) or the color map, and a
scheme. **Color 1** is the source exactly. **Colors 2 to 4** are the same colors turned round
the wheel by the scheme's angles: each keeps its strength and its light, which are its place on the
color map's disc, so nothing else about them changes.

A ``PartSource`` works them out for one source theme and serves every layer of a plan; the
``ColorMap`` does the same for its own. A ``PartTheme`` is one layer's tables of it, at that
layer's brightness. Sources that stand still are worked out once, when the plan is compiled.
Those that move (a cover's colors, the notes', the cycling themes) are looked at again at most
every ``STEP_SECONDS``.

The themes' names are from before the colors had numbers: saved scenes and layers have them.

No NumPy here: the web service imports this package.
"""
import math
from typing import Any, Dict, Optional, Protocol, Sequence, Tuple

from .base import BaseTheme
from .color_map import color_at, point_of
from .color_stops import ColorStop, build_lut
from .gradients import DynamicLateralGradientTheme, OceanTheme
from .harmony import NEIGHBORS, OPPOSITE, SAME_FAMILY, SCHEMES, Harmony, turns_of
from .live import LUT_SIZE, OVERFLOW_LAYERS, LiveTheme, Table
from .oklab import RGB, to_rgb

COLOR1, COLOR2 = "display_main", "display_support"
COLOR3, COLOR4 = "display_accent", "display_accent2"
PART_NAMES = (COLOR1, COLOR2, COLOR3, COLOR4)

STEP_SECONDS = 0.05  # between two looks at a source that moves
STILL_SAMPLES, MOVING_SAMPLES = LUT_SIZE, 8  # colors read along a source

Tables = Tuple[Sequence[ColorStop], ...]


class Source(Protocol):
    """What a ``PartTheme`` draws from: a ``PartSource``, or the ``ColorMap``."""

    axis: str

    def look(self, now: float) -> None:
        """Work the colors out again if they moved."""

    def stops(self, part: int) -> Tables:
        """The colors of Color ``part`` + 1; the same object until they change."""

    def tables(self, part: int, brightness: float) -> Tuple[Table, ...]:
        """Its lookup tables, built once for all layers of one brightness."""


class PartSource:
    """Colors 1 to 4 of one theme."""

    def __init__(self, theme: BaseTheme, harmony: Harmony) -> None:
        self.theme = theme  # its own instance, at full brightness
        self.turns = (0.0, *turns_of(harmony))
        self.axis = "height" if theme.gradient_axis == "height" else "column"
        self.cycles = isinstance(theme, DynamicLateralGradientTheme)
        self.moves = self.cycles or isinstance(theme, LiveTheme)
        self._read: Any = None  # the live theme's tables these colors come from
        self._next = -math.inf
        self._colors: Tables = ()
        self._stops: Dict[int, Tables] = {}
        self._built: Dict[Tuple[int, float], Tuple[Table, ...]] = {}
        self._read_colors()

    def look(self, now: float) -> None:
        """Read the source again if it moved."""
        if not self.moves or now < self._next:
            return
        if not self.cycles and self.theme._shown is self._read:  # type: ignore[attr-defined]
            return
        self._next = now + STEP_SECONDS
        self._read_colors()

    def _read_colors(self) -> None:
        self._read = getattr(self.theme, "_shown", None)
        count = MOVING_SAMPLES if self.moves else STILL_SAMPLES
        places = [index / (count - 1) for index in range(count)]
        up = self.axis == "height"
        self._colors = tuple(
            tuple((place, self.theme.get_overflow_color(layer, place if up else 0.5, 0.5 if up else place))
                  for place in places)
            for layer in range(OVERFLOW_LAYERS + 1)
        )
        self._stops.clear()
        self._built.clear()

    def stops(self, part: int) -> Tables:
        stops = self._stops.get(part)
        if stops is None:
            turn = self.turns[part]
            stops = tuple(tuple((place, turned(rgb, turn)) for place, rgb in layer) for layer in self._colors)
            self._stops[part] = stops
        return stops

    def tables(self, part: int, brightness: float) -> Tuple[Table, ...]:
        built = self._built.get((part, brightness))
        if built is None:
            built = tuple(build_lut(layer, brightness, LUT_SIZE) for layer in self.stops(part))
            self._built[part, brightness] = built
        return built


def turned(rgb: Sequence[int], turn: float) -> RGB:
    """The color at the same place on the disc, ``turn`` degrees further round the ring."""
    if turn % 360.0 == 0.0:
        return rgb[0], rgb[1], rgb[2]
    hue, strength, light = point_of(rgb)
    lightness, a, b = color_at(hue + turn, strength)
    return to_rgb((lightness * light, a * light, b * light))


class PartTheme(LiveTheme):
    """One layer's Color 1 to 4."""

    category = "shared"
    part = 0

    def __init__(self, brightness_boost: float = 1.0, source: Optional[Source] = None):
        # Without a source it is the color of ``ocean``: a theme can be asked for by name.
        BaseTheme.__init__(self, brightness_boost=brightness_boost)
        self.source: Source = source or PartSource(OceanTheme(), Harmony())
        self.by_column = self.source.axis == "column"
        self.gradient_axis = self.source.axis
        self._stops: Optional[Tables] = None
        self.follow()

    def follow(self) -> None:
        """Take the source's newest colors. Once a frame; it compares one reference."""
        stops = self.source.stops(self.part)
        if stops is not self._stops:
            self._stops = stops
            self._shown = self.source.tables(self.part, self.brightness_boost)

    def update(self, colors: Any, now: float) -> None:
        raise TypeError("a part follows its source")


class FirstColor(PartTheme):
    name, display_name, part = COLOR1, "Color 1", 0
    description = "The display's shared theme or color, exactly"
    badge_stops = ((0.0, (30, 60, 200)), (1.0, (90, 190, 255)))


class SecondColor(PartTheme):
    name, display_name, part = COLOR2, "Color 2", 1
    description = "Color 1 turned round the color wheel, by the scheme"
    badge_stops = ((0.0, (0, 130, 120)), (1.0, (60, 230, 200)))


class ThirdColor(PartTheme):
    name, display_name, part = COLOR3, "Color 3", 2
    description = "Color 1 turned round the color wheel the other way, or to its opposite"
    badge_stops = ((0.0, (120, 40, 200)), (1.0, (200, 130, 255)))


class FourthColor(PartTheme):
    name, display_name, part = COLOR4, "Color 4", 3
    description = "Another one, in the schemes that have four colors. In the others it is Color 3"
    badge_stops = ((0.0, (200, 100, 0)), (1.0, (255, 180, 60)))


PART_THEMES = (FirstColor, SecondColor, ThirdColor, FourthColor)
_THEME_OF = dict(zip(PART_NAMES, PART_THEMES))


def part_theme(name: str, brightness: float, source: Source) -> PartTheme:
    return _THEME_OF[name](brightness, source)


__all__ = [
    "COLOR1", "COLOR2", "COLOR3", "COLOR4", "NEIGHBORS", "OPPOSITE", "PART_NAMES", "PART_THEMES",
    "PartSource", "PartTheme", "SAME_FAMILY", "SCHEMES", "STEP_SECONDS", "Source", "part_theme", "turned",
]
