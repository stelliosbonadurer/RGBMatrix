"""The display's shared colors, as themes a layer can pick: main, support, and two accents.

The display has one source theme (or a rotation through several) and a scheme. **Main** is
the source exactly. **Support** is the source, darker and softer, for what sits
behind. **Accent** is one bright color that stands out from the source; the **second accent**
is another, in the schemes that have four colors, and the same in the others.

A ``PartSource`` works both out for one source theme and serves every layer of a plan; a
``PartTheme`` is one layer's tables of it, at that layer's brightness. Sources that stand
still are worked out once, when the plan is compiled. Those that move (a cover's colors,
the notes', the cycling themes, the color map's) are looked at again at most every ``STEP_SECONDS``.

No NumPy here: the web service imports this package.
"""
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .base import BaseTheme
from .color_stops import ColorStop, build_lut
from .gradients import DynamicLateralGradientTheme, OceanTheme
from .harmony import NEIGHBORS, OPPOSITE, SAME_FAMILY, SCHEMES, Harmony, Steered, turns_of
from .live import LUT_SIZE, OVERFLOW_LAYERS, LiveTheme
from .oklab import RGB, Lab, at_hue, hue, to_lab, to_rgb, turned

MAIN, SUPPORT = "display_main", "display_support"
ACCENT, ACCENT2 = "display_accent", "display_accent2"
PART_NAMES = (MAIN, SUPPORT, ACCENT, ACCENT2)

STEP_SECONDS = 0.05  # between two looks at a source that moves
STILL_SAMPLES, MOVING_SAMPLES = 16, 8  # colors read along a source
SUPPORT_LIGHTNESS = 0.66  # of the source's at the same place: a bit over a quarter of the light
SUPPORT_DARKEST = 0.2  # below this the panel shows about nothing
SUPPORT_SEEN = 0.32  # and from here it is easy to see. Dark sources give it this if they are
SUPPORT_NEXT_TO = 0.85  # lighter themselves, by this much
SUPPORT_CHROMA = 0.85  # of what the darker color would keep
ACCENT_LIGHTNESS = (0.76, 0.9)  # at the foot and the top of the bars
FAMILY_CHROMA, ACCENT_CHROMA = 0.07, 0.17
OVERFLOW_WHITE = (0.0, 0.35, 0.65)  # how far each overflow layer of the accent goes toward white
GRAY = 0.035  # chroma below this has no hue worth following
FAINT = 0.15  # and on the color map, strength; the accents have all of theirs from twice this
# How much a source's hues agree, 0 to 1: a rainbow about 0.2, most themes over 0.8. Below
# the first it has no main hue and the accent is near white; above the second it is full.
NO_HUE, ONE_HUE = 0.35, 0.65
COVER_REACH = 60.0  # a cover's own color this near the wanted hue is used instead

Tables = Tuple[Sequence[ColorStop], ...]


def _apart(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


class PartSource:
    """The support and accent colors that go with one theme."""

    def __init__(self, theme: BaseTheme, harmony: Harmony) -> None:
        self.theme = theme  # its own instance, at full brightness
        self.harmony = harmony  # but the color map has its own, which can move
        self.axis = "height" if theme.gradient_axis == "height" else "column"
        self.cycles = isinstance(theme, DynamicLateralGradientTheme)
        self.moves = self.cycles or isinstance(theme, LiveTheme)
        self._read: Any = None  # the live theme's tables these colors come from
        self._next = -math.inf
        self._side = 1.0  # which way round the neighbors lie
        self.support: Tables = ()
        self.accent: Tables = ()
        self.accent2: Tables = ()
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
            built = tuple(build_lut(layer, brightness, LUT_SIZE) for layer in self.stops(part))
            self._built[part, brightness] = built
        return built

    def stops(self, part: str) -> Tables:
        return {SUPPORT: self.support, ACCENT: self.accent, ACCENT2: self.accent2}[part]

    def _work_out(self, covers: Optional[Mapping[str, Any]]) -> None:
        self._read = getattr(self.theme, "_shown", None)
        steered: Optional[Steered] = getattr(self.theme, "steered", None)
        if steered is not None:
            places = [place for place, _rgb in steered.under[0]]
            layers = [[to_lab(rgb) for _place, rgb in stops] for stops in steered.under]
        else:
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
        # Fades in above the limit, so a source that softens doesn't lose its accent at once.
        colored = min(1.0, max(0.0, chroma / len(places) / GRAY - 1.0))
        agree = math.hypot(a, b) / chroma if colored else 0.0
        light = parts_light = 1.0
        if steered is not None:  # the accents' hues are chosen, however wide the bars' range is
            main, turns, strength, light, parts_light, _under = steered
            agree, colored = 1.0, min(1.0, max(0.0, (strength - FAINT) / FAINT))
        else:
            if self.harmony.scheme == NEIGHBORS and not self.moves:
                self._side = self._clearer_side(layers[0], main)
            turns = turns_of(self.harmony, self._side)
        self.support = tuple(
            tuple((place, to_rgb(_support(color, turns.support, light, parts_light)))
                  for place, color in zip(places, layer))
            for layer in layers
        )
        full = colored * min(1.0, max(0.0, (agree - NO_HUE) / (ONE_HUE - NO_HUE)))
        light = min(light, parts_light)
        self.accent, self.accent2 = (
            _accent(self._wanted(main, turn, turns.pale, covers), full, turns.pale, light)
            for turn in (turns.accent, turns.accent2)
        )
        self._built.clear()

    @staticmethod
    def _wanted(main: float, turn: float, pale: float, covers: Optional[Mapping[str, Any]]) -> float:
        return main + turn if covers is None or pale else _cover_hue(covers, main + turn, main)

    def _clearer_side(self, colors: List[Lab], main: float) -> float:
        """The way round on which the accent is farther from every color of the source.

        Only for a source that stands still: on one that moves it could jump."""
        def nearest(side: float) -> float:
            _l, a, b = at_hue(1.0, ACCENT_CHROMA, main + side * self.harmony.distance)
            return min(math.hypot(a - color[1], b - color[2]) for color in colors)
        return 1.0 if nearest(1.0) >= nearest(-1.0) else -1.0


def _support(color: Lab, turn: float, light: float, parts_light: float) -> Lab:
    lightness = max(SUPPORT_DARKEST * light, color[0] * SUPPORT_LIGHTNESS,
                    min(SUPPORT_SEEN * light, color[0] * SUPPORT_NEXT_TO))
    part = SUPPORT_CHROMA * min(1.0, lightness / color[0]) * parts_light if color[0] > 0.0 else 0.0
    return turned((lightness * parts_light, color[1] * part, color[2] * part), turn)


def _accent(wanted: float, full: float, pale: float, light: float) -> Tables:
    """``full``: how much of its color it may have; the less, the whiter."""
    chroma = (ACCENT_CHROMA + (FAMILY_CHROMA - ACCENT_CHROMA) * pale) * full
    lift = 0.14 * (1.0 - chroma / ACCENT_CHROMA)
    ends = [at_hue(min(0.98, level + lift), chroma, wanted) for level in ACCENT_LIGHTNESS]
    return tuple(
        tuple((float(place), to_rgb((
            (l + (1.0 - l) * white) * light, a * (1.0 - white) * light, b * (1.0 - white) * light)))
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
        self.source = source or PartSource(OceanTheme(), Harmony())
        self.by_column = self.part == SUPPORT and self.source.axis == "column"
        self.gradient_axis = "column" if self.by_column else "height"
        self._stops: Optional[Tables] = None
        self.follow()

    def follow(self) -> None:
        """Take the source's newest colors. Once a frame; it compares one reference."""
        stops = self.source.stops(self.part)
        if stops is not self._stops:
            self._stops = stops
            self._shown = self.source.tables(self.part, self.brightness_boost)

    def update(self, colors: Optional[Mapping[str, Any]], now: float) -> None:
        raise TypeError("a part follows its source")


class MainPart(OceanTheme):
    """Stands for the source itself, which layers use directly (``SharedColors``)."""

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


class SecondAccentPart(PartTheme):
    name = ACCENT2
    description = "Another bright color, in the schemes that have four. In the others it is the accent"
    part = ACCENT2
    badge_stops = ((0.0, (90, 210, 150)), (1.0, (180, 240, 205)))


PART_THEMES = (MainPart, SupportPart, AccentPart, SecondAccentPart)
_THEME_OF = {theme.part: theme for theme in PART_THEMES[1:]}  # type: ignore[attr-defined]


def part_theme(part: str, brightness: float, source: PartSource) -> PartTheme:
    return _THEME_OF[part](brightness, source)

__all__ = [
    "ACCENT", "ACCENT2", "MAIN", "NEIGHBORS", "OPPOSITE", "PART_NAMES", "PART_THEMES", "PartSource",
    "PartTheme", "SAME_FAMILY", "SCHEMES", "STEP_SECONDS", "SUPPORT", "part_theme",
]
