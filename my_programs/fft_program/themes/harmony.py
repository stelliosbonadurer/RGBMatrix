"""How hues go together round the color wheel: the schemes of the shared colors' parts, and
the ways the bars' top color follows from their bottom one (ADR-0016).

Everything here is degrees of OKLab hue away from a base. A **distance** says how far apart
the colors of a scheme lie; a negative one mirrors it. ``programs/color_map.js`` has the
same rules for the page, held to the same test vectors.

No NumPy here: the web service imports this package.
"""
from typing import NamedTuple, Sequence, Tuple

from .color_stops import ColorStop

SAME, SAME_FAMILY, NEIGHBORS, OPPOSITE = "same", "family", "neighbors", "opposite"
TRIAD, TETRAD, FREE, WHITE = "triad", "tetrad", "free", "white"
SCHEMES = (SAME_FAMILY, NEIGHBORS, OPPOSITE, TRIAD, TETRAD, FREE)  # for the parts
TOPS = (SAME, WHITE, NEIGHBORS, TRIAD, OPPOSITE, FREE)  # for the bars' top color
DISTANCE, DISTANCE_MAX = 50.0, 90.0  # nearer, an accent is lost in some themes
ANGLES = (-50.0, 50.0, 180.0)


class Harmony(NamedTuple):
    scheme: str = NEIGHBORS
    distance: float = DISTANCE
    complement: bool = False  # the opposite too, for neighbors and a triad
    angles: Tuple[float, float, float] = ANGLES  # support, accent, second accent, when free


class Turns(NamedTuple):
    """Each part's hue, from Main's. ``pale``: accents that are a light tint of it."""

    support: float
    accent: float
    accent2: float
    pale: float = 0.0


def turns_of(harmony: Harmony, side: float = 1.0) -> Turns:
    """Where a scheme puts the parts. One with only three colors gives both accents the same."""
    scheme, distance = harmony.scheme, harmony.distance * side
    if scheme == SAME_FAMILY:
        return Turns(0.0, 0.0, 0.0, 1.0)
    if scheme == OPPOSITE:
        return Turns(0.0, 180.0, 180.0)
    if scheme == NEIGHBORS:
        return Turns(-distance, distance, 180.0 if harmony.complement else distance)
    if scheme == TRIAD:
        return Turns(180.0 + distance, 180.0 - distance, 180.0 if harmony.complement else 180.0 - distance)
    if scheme == TETRAD:
        return Turns(distance, 180.0, 180.0 + distance)
    return Turns(*harmony.angles)


def top_angle(top: str, distance: float) -> float:
    """The top color's hue, from the bottom one's; not for ``FREE``."""
    return {SAME: 0.0, WHITE: 0.0, NEIGHBORS: distance, OPPOSITE: 180.0,
            TRIAD: (180.0 - distance if distance >= 0.0 else -180.0 - distance)}[top]


class Steered(NamedTuple):
    """What the parts need of a color map that is being steered."""

    hue: float  # what the turns count from: midway between the two points
    turns: Turns
    strength: float  # of the stronger point
    light: float  # of Main in a dip through dark, 1 to 0 and back
    parts_light: float  # of the parts' own dip, while a scheme changes
    under: Tuple[Sequence[ColorStop], ...]  # Main's colors as the support takes them


__all__ = [
    "ANGLES", "DISTANCE", "DISTANCE_MAX", "FREE", "Harmony", "NEIGHBORS", "OPPOSITE", "SAME",
    "SAME_FAMILY", "SCHEMES", "Steered", "TETRAD", "TOPS", "TRIAD", "Turns", "WHITE", "top_angle", "turns_of",
]
