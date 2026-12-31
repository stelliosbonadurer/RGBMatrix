"""The display's shared colors, as three themes a layer can pick: main, support, accent.

The display has one source theme (or a rotation through several) and a scheme. **Main** is
the source exactly. **Support** is the source at about half its brightness, for what sits
behind. **Accent** is one bright color that stands out from the source.

A ``PartSource`` works both out for one source theme and serves every layer of a plan; a
``PartTheme`` is one layer's tables of it, at that layer's brightness. Sources that stand
still are worked out once, when the plan is compiled. Those that move (a cover's colors,
the notes', the cycling themes) are looked at again at most every ``STEP_SECONDS``.

No NumPy here: the web service imports this package.
"""
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .base import BaseTheme
from .color_stops import ColorStop, build_lut
from .gradients import DynamicLateralGradientTheme, OceanTheme
from .live import LUT_SIZE, OVERFLOW_LAYERS, LiveTheme
from .oklab import RGB, Lab, at_hue, hue, to_lab, to_rgb, turned

MAIN, SUPPORT, ACCENT = "display_main", "display_support", "display_accent"
PART_NAMES = (MAIN, SUPPORT, ACCENT)
SAME_FAMILY, NEIGHBORS, OPPOSITE = "family", "neighbors", "opposite"
SCHEMES = (SAME_FAMILY, NEIGHBORS, OPPOSITE)

STEP_SECONDS = 0.05  # between two looks at a source that moves
STILL_SAMPLES, MOVING_SAMPLES = 16, 8  # colors read along a source
SUPPORT_LIGHTNESS = 0.5  # of the source's at the same place: about an eighth of the light
SUPPORT_DARKEST = 0.2  # below this the panel shows about nothing
SUPPORT_CHROMA = 0.85  # of what the darker color would keep
SUPPORT_TURN, ACCENT_TURN = 45.0, 50.0  # degrees of hue away, for neighbors
ACCENT_LIGHTNESS = (0.76, 0.9)  # at the foot and the top of the bars
FAMILY_CHROMA, ACCENT_CHROMA = 0.07, 0.17
OVERFLOW_WHITE = (0.0, 0.35, 0.65)  # how far each overflow layer of the accent goes toward white
GRAY = 0.035  # chroma below this has no hue worth following
# How much a source's hues agree, 0 to 1: a rainbow about 0.2, most themes over 0.8. Below
# the first it has no main hue and the accent is near white; above the second it is full.
NO_HUE, ONE_HUE = 0.35, 0.65
COVER_REACH = 60.0  # a cover's own color this near the wanted hue is used instead

Tables = Tuple[Sequence[ColorStop], ...]


def _apart(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


class PartSource:
    """The support and accent colors that go with one theme."""

    def __init__(self, theme: BaseTheme, scheme: str) -> None:
        self.theme = theme  # its own instance, at full brightness
        self.scheme = scheme
        self.axis = "height" if theme.gradient_axis == "height" else "column"
        self.cycles = isinstance(theme, DynamicLateralGradientTheme)
        self.moves = self.cycles or isinstance(theme, LiveTheme)
        self._read: Any = None  # the live theme's tables these colors come from
        self._next = -math.inf
        self._side = 1.0  # which way round the neighbors lie
        self.support: Tables = ()
        self.accent: Tables = ()
        self._built: Dict[Tuple[str, float], Tuple[Tuple[RGB, ...], ...]] = {}
        self._work_out(None)

    def look(self, now: float, covers: Optional[Mapping[str, Any]] = None) -> None:
        """Work the colors out again if the source moved. ``covers``: the album themes'."""
        if not self.moves or now < self._next:
            return
        if not self.cycles and self.theme._shown is self._read:  # type: ignore[attr-defined]
            return
        self._next = now + STEP_SECONDS
        self._work_out(covers if self.theme.category == "album" else None)

    def tables(self, part: str, brightness: float) -> Tuple[Tuple[RGB, ...], ...]:
        """The part's lookup tables, built once for all layers of one brightness."""
        built = self._built.get((part, brightness))
        if built is None:
            stops = self.support if part == SUPPORT else self.accent
            built = tuple(build_lut(layer, brightness, LUT_SIZE) for layer in stops)
            self._built[part, brightness] = built
        return built

    def _work_out(self, covers: Optional[Mapping[str, Any]]) -> None:
        self._read = getattr(self.theme, "_shown", None)
        count = MOVING_SAMPLES if self.moves else STILL_SAMPLES
        places = [index / (count - 1) for index in range(count)]
        up = self.axis == "height"
        layers = [
            [to_lab(self.theme.get_overflow_color(layer, place if up else 0.5, 0.5 if up else place))
             for place in places]
            for layer in range(OVERFLOW_LAYERS + 1)
        ]
        a = sum(color[1] for color in layers[0])
        b = sum(color[2] for color in layers[0])
        chroma = sum(math.hypot(color[1], color[2]) for color in layers[0])
        main = math.degrees(math.atan2(b, a)) % 360.0
        agree = math.hypot(a, b) / chroma if chroma > GRAY * count else 0.0
        if self.scheme == NEIGHBORS and not self.moves:
            self._side = self._clearer_side(layers[0], main)
        self.support = tuple(
            tuple((place, to_rgb(self._support(color))) for place, color in zip(places, layer))
            for layer in layers
        )
        self.accent = self._accent(main, agree, covers)
        self._built.clear()

    @staticmethod
    def _clearer_side(colors: List[Lab], main: float) -> float:
        """The way round on which the accent is farther from every color of the source.

        Only for a source that stands still: on one that moves it could jump."""
        def nearest(side: float) -> float:
            _l, a, b = at_hue(1.0, ACCENT_CHROMA, main + side * ACCENT_TURN)
            return min(math.hypot(a - color[1], b - color[2]) for color in colors)
        return 1.0 if nearest(1.0) >= nearest(-1.0) else -1.0

    def _support(self, color: Lab) -> Lab:
        lightness = max(SUPPORT_DARKEST, color[0] * SUPPORT_LIGHTNESS)
        part = SUPPORT_CHROMA * min(1.0, lightness / color[0]) if color[0] > 0.0 else 0.0
        softer = (lightness, color[1] * part, color[2] * part)
        return turned(softer, -self._side * SUPPORT_TURN) if self.scheme == NEIGHBORS else softer

    def _accent(self, main: float, agree: float, covers: Optional[Mapping[str, Any]]) -> Tables:
        full = min(1.0, max(0.0, (agree - NO_HUE) / (ONE_HUE - NO_HUE)))
        chroma = FAMILY_CHROMA if self.scheme == SAME_FAMILY else ACCENT_CHROMA
        wanted = main
        if self.scheme != SAME_FAMILY:
            wanted += 180.0 if self.scheme == OPPOSITE else self._side * ACCENT_TURN
            if covers is not None:
                wanted = _cover_hue(covers, wanted, main)
        low, high = ACCENT_LIGHTNESS
        lift = 0.14 * (1.0 - full * chroma / ACCENT_CHROMA)  # the less color, the whiter
        ends = [at_hue(min(0.98, level + lift), chroma * full, wanted) for level in (low, high)]
        return tuple(
            tuple((float(place), to_rgb((l + (1.0 - l) * white, a * (1.0 - white), b * (1.0 - white))))
                  for place, (l, a, b) in enumerate(ends))
            for white in OVERFLOW_WHITE
        )


def _cover_hue(covers: Mapping[str, Any], wanted: float, main: float) -> float:
    """The cover's own hue nearest to ``wanted``, if it has one near and clear of ``main``."""
    hues = [
        hue(color)
        for colors in covers.values() for _place, rgb in colors.stops
        for color in (to_lab(rgb),) if math.hypot(color[1], color[2]) >= 2 * GRAY
    ]
    best = min(hues, key=lambda one: _apart(one, wanted), default=wanted)
    return best if _apart(best, wanted) <= COVER_REACH and _apart(best, main) >= 30.0 else wanted


class PartTheme(LiveTheme):
    """One layer's support or accent."""

    category = "shared"
    part = SUPPORT

    def __init__(self, brightness_boost: float = 1.0, source: Optional[PartSource] = None):
        # Without a source it is the part of ``ocean``: a theme can be asked for by name.
        BaseTheme.__init__(self, brightness_boost=brightness_boost)
        self.source = source or PartSource(OceanTheme(), NEIGHBORS)
        self.by_column = self.part == SUPPORT and self.source.axis == "column"
        self.gradient_axis = "column" if self.by_column else "height"
        self._stops: Optional[Tables] = None
        self.follow()

    def follow(self) -> None:
        """Take the source's newest colors. Once a frame; it compares one reference."""
        stops = self.source.support if self.part == SUPPORT else self.source.accent
        if stops is not self._stops:
            self._stops = stops
            self._shown = self.source.tables(self.part, self.brightness_boost)

    def update(self, colors: Optional[Mapping[str, Any]], now: float) -> None:
        raise TypeError("a part follows its source")


class MainPart(OceanTheme):
    """Stands for the source itself, which layers use directly (``part_theme``)."""

    name = MAIN
    description = "The display's shared theme, exactly. For the main bars"
    category = "shared"
    badge_stops = ((0.0, (30, 60, 200)), (1.0, (90, 190, 255)))


class SupportPart(PartTheme):
    name = SUPPORT
    description = "The shared theme's darker, softer partner. For what sits behind"
    part = SUPPORT
    badge_stops = ((0.0, (14, 30, 70)), (1.0, (44, 80, 118)))


class AccentPart(PartTheme):
    name = ACCENT
    description = "A bright color that stands out from the shared theme. For small or quick things"
    part = ACCENT
    badge_stops = ((0.0, (255, 160, 60)), (1.0, (255, 205, 130)))


PART_THEMES = (MainPart, SupportPart, AccentPart)

__all__ = [
    "ACCENT", "MAIN", "NEIGHBORS", "OPPOSITE", "PART_NAMES", "PART_THEMES", "PartSource",
    "PartTheme", "SAME_FAMILY", "SCHEMES", "STEP_SECONDS", "SUPPORT",
]
