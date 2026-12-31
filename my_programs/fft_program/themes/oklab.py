"""OKLab without NumPy: colors as (lightness, a, b), where equal steps look about equal.

``core/album_palette.py`` has the NumPy version, for a whole cover at once; a test keeps
the two the same.
"""
import math
from typing import Sequence, Tuple

RGB = Tuple[int, int, int]
Lab = Tuple[float, float, float]

_LINEAR = tuple(
    v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    for v in (channel / 255.0 for channel in range(256))
)


def to_lab(rgb: Sequence[int]) -> Lab:
    r, g, b = _LINEAR[rgb[0]], _LINEAR[rgb[1]], _LINEAR[rgb[2]]
    long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    middle = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * long + 0.7936177850 * middle - 0.0040720468 * short,
        1.9779984951 * long - 2.4285922050 * middle + 0.4505937099 * short,
        0.0259040371 * long + 0.7827717662 * middle - 0.8086757660 * short,
    )


def _linear(lightness: float, a: float, b: float) -> Tuple[float, float, float]:
    long = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    middle = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * long - 3.3077115913 * middle + 0.2309699292 * short,
        -1.2684380046 * long + 2.6097574011 * middle - 0.3413193965 * short,
        -0.0041960863 * long - 0.7034186147 * middle + 1.7076147010 * short,
    )


def _shown(color: Tuple[float, float, float]) -> bool:
    return min(color) >= -0.0005 and max(color) <= 1.0005


def to_rgb(lab: Lab) -> RGB:
    """The nearest displayable color: too much chroma is reduced, never the lightness."""
    lightness, a, b = min(1.0, max(0.0, lab[0])), lab[1], lab[2]
    linear = _linear(lightness, a, b)
    if not _shown(linear):
        low, high = 0.0, 1.0
        for _ in range(8):
            part = (low + high) / 2
            if _shown(_linear(lightness, a * part, b * part)):
                low = part
            else:
                high = part
        linear = _linear(lightness, a * low, b * low)
    red, green, blue = (
        int(round(255.0 * (v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)))
        for v in (min(1.0, max(0.0, channel)) for channel in linear)
    )
    return red, green, blue


def hue(lab: Lab) -> float:
    return math.degrees(math.atan2(lab[2], lab[1])) % 360.0


def at_hue(lightness: float, chroma: float, degrees: float) -> Lab:
    turn = math.radians(degrees)
    return lightness, chroma * math.cos(turn), chroma * math.sin(turn)


def turned(lab: Lab, degrees: float) -> Lab:
    """The same color at a hue ``degrees`` further round."""
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return lab[0], lab[1] * cos - lab[2] * sin, lab[1] * sin + lab[2] * cos


__all__ = ["Lab", "at_hue", "hue", "to_lab", "to_rgb", "turned"]
