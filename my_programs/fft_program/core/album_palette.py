"""Four color themes from one album cover, for ``themes/album.py``.

Runs once per song on the song finder's thread, never per frame. Colors are compared
and blended in OKLab, where equal distances look about equally different.

- ``album``: the most used colors, dark to bright.
- ``album_vivid``: the most colorful ones, however little of the cover they take.
- ``album_contrast``: the two that differ most.
- ``album_skyline``: the main colors from left to right instead of up the bars.

The panel shows near-black as nothing, so dark colors are lifted (or left out when
brighter ones exist). A cover without color gives grays: no hue is ever made up.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

RGB = tuple[int, int, int]
Stops = tuple[tuple[float, RGB], ...]

COVER_SIZE = 64
CLUSTERS = 10
ROUNDS = 12
MERGE_DISTANCE = 0.07  # colors closer than this count as one
SMALLEST_SHARE = 0.004  # of the cover: less is a speck or an edge
DARK = 0.25  # OKLab lightness that is as good as black on the panel
GRAY = 0.035  # chroma below this has no hue worth showing
STOPS = 9
OVERFLOW_WHITE = (0.35, 0.65)  # how far the overflow layers go toward white

_TO_LMS = np.array(((0.4122214708, 0.5363325363, 0.0514459929),
                    (0.2119034982, 0.6806995451, 0.1073969566),
                    (0.0883024619, 0.2817188376, 0.6299787005)))
_TO_LAB = np.array(((0.2104542553, 0.7936177850, -0.0040720468),
                    (1.9779984951, -2.4285922050, 0.4505937099),
                    (0.0259040371, 0.7827717662, -0.8086757660)))
_FROM_LMS, _FROM_LAB = np.linalg.inv(_TO_LMS), np.linalg.inv(_TO_LAB)


@dataclass(frozen=True, slots=True)
class ThemeColors:
    """One theme's color stops, and those of its overflow layers."""

    stops: Stops
    overflow: tuple[Stops, ...]


def to_lab(rgb: np.ndarray) -> np.ndarray:
    value = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _TO_LMS.T) @ _TO_LAB.T


def _linear(lab: np.ndarray) -> np.ndarray:
    return ((lab @ _FROM_LAB.T) ** 3) @ _FROM_LMS.T


def to_rgb(lab: np.ndarray) -> RGB:
    """The nearest displayable color: too much chroma is reduced, never the lightness."""
    lab = np.array((min(1.0, max(0.0, lab[0])), lab[1], lab[2]))
    low, high = 0.0, 1.0
    linear = _linear(lab)
    if linear.min() < -1e-6 or linear.max() > 1.0 + 1e-6:
        for _ in range(12):
            middle = (low + high) / 2
            linear = _linear(lab * (1.0, middle, middle))
            if linear.min() < 0.0 or linear.max() > 1.0:
                high = middle
            else:
                low = middle
        linear = _linear(lab * (1.0, low, low))
    linear = np.clip(linear, 0.0, 1.0)
    value = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    red, green, blue = (int(round(channel * 255)) for channel in value)
    return red, green, blue


def cover_colors(rgb: bytes) -> list[tuple[float, np.ndarray]]:
    """The cover's distinct colors as (share, OKLab), most used first."""
    # Every other pixel each way: a quarter of the work, for much the same colors.
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(COVER_SIZE, COVER_SIZE, 3)[::2, ::2]
    lab = to_lab(pixels.reshape(-1, 3))
    # k-means from the farthest points, so the same cover always gives the same colors.
    centers = [lab.mean(axis=0)]
    distance = ((lab - centers[0]) ** 2).sum(axis=1)
    while len(centers) < CLUSTERS and distance.max() > 1e-5:
        centers.append(lab[int(distance.argmax())])
        distance = np.minimum(distance, ((lab - centers[-1]) ** 2).sum(axis=1))
    points = np.array(centers)
    for _ in range(ROUNDS):
        nearest = ((lab[:, None] - points[None]) ** 2).sum(axis=2).argmin(axis=1)
        for index in range(len(points)):
            members = lab[nearest == index]
            if len(members):
                points[index] = members.mean(axis=0)
    counts = np.bincount(nearest, minlength=len(points))
    found = [(count / len(lab), point) for count, point in zip(counts, points) if count]
    found.sort(key=lambda item: -item[0])
    distinct: list[tuple[float, np.ndarray]] = []
    for share, color in found:
        for index, (other_share, other) in enumerate(distinct):
            if np.linalg.norm(color - other) < MERGE_DISTANCE:
                total = share + other_share
                distinct[index] = (total, (other * other_share + color * share) / total)
                break
        else:
            distinct.append((share, color))
    kept = [item for item in distinct if item[0] >= SMALLEST_SHARE] or distinct[:1]
    return sorted(kept, key=lambda item: -item[0])


def chroma(lab: np.ndarray) -> float:
    return float(np.hypot(lab[1], lab[2]))


def _shade(lab: np.ndarray, lightness: float, saturate: float = 1.0) -> np.ndarray:
    """The same hue at another lightness; its chroma scales with it, as light would."""
    scale = saturate * (lightness / lab[0] if lab[0] > 0.05 else 1.0)
    return np.array((lightness, lab[1] * min(scale, 2.5), lab[2] * min(scale, 2.5)))


def _spread(colors: list[np.ndarray], low: float, high: float) -> list[np.ndarray]:
    """Dark to bright, covering at least ``low`` to ``high`` and keeping their steps."""
    colors = sorted(colors, key=lambda color: color[0])
    if len(colors) == 1:
        middle = min(max(colors[0][0], low + 0.1), high - 0.05)
        return [_shade(colors[0], level) for level in (low, middle, high)]
    first, last = colors[0][0], colors[-1][0]
    span = max(last - first, 1e-6)
    return [
        _shade(color, low + (color[0] - first) / span * (max(high, last) - low))
        for color in colors
    ]


def _blend(colors: list[np.ndarray], at: list[float] | None = None) -> ThemeColors:
    """Stops along OKLab lines between ``colors``, and the overflow layers' stops."""
    places = np.linspace(0.0, 1.0, len(colors)) if at is None else np.array(at)
    steps = np.linspace(0.0, 1.0, STOPS)
    table = np.array(colors)
    line = np.stack([np.interp(steps, places, table[:, axis]) for axis in range(3)], axis=1)
    white = np.array((1.0, 0.0, 0.0))

    def stops(amount: float) -> Stops:
        return tuple(
            (float(step), to_rgb(color + (white - color) * amount))
            for step, color in zip(steps, line)
        )

    return ThemeColors(stops(0.0), tuple(stops(amount) for amount in OVERFLOW_WHITE))


def _places(shares: list[float]) -> list[float]:
    """Where each color goes, 0 to 1: its stretch grows with its share of the cover."""
    widths = np.sqrt(shares)
    middles = np.cumsum(widths) - widths / 2
    return ((middles - middles[0]) / (middles[-1] - middles[0])).tolist()


def _album(colors: list[tuple[float, np.ndarray]]) -> ThemeColors:
    # Grays count for less than colors, so a small dull one doesn't push in.
    lit = sorted(
        (item for item in colors if item[1][0] >= DARK),
        key=lambda item: -item[0] * (chroma(item[1]) + 0.03),
    )[:4]
    if len(lit) < 2:
        return _blend(_spread([(lit or colors)[0][1]], 0.42, 0.82))
    least = 0.2 * lit[0][0]
    lit = [item for item in lit if item[0] >= least] or lit[:1]
    lit.sort(key=lambda item: item[1][0])
    spread = _spread([color for _share, color in lit], 0.45, 0.82)
    if len(spread) != len(lit):
        return _blend(spread)
    return _blend(spread, _places([share for share, _color in lit]))


def _vivid(colors: list[tuple[float, np.ndarray]]) -> ThemeColors:
    # Near-black's hue is noise, and brightening it would invent a color.
    ranked = sorted(
        (item for item in colors if chroma(item[1]) >= GRAY and item[1][0] >= DARK),
        key=lambda item: -chroma(item[1]) * item[0] ** 0.2,
    )
    if not ranked:  # no color at all: silver to white
        gray = np.array((0.5, 0.0, 0.0))
        return _blend([_shade(gray, 0.55), _shade(gray, 0.97)])
    strongest = chroma(ranked[0][1])
    picked: list[np.ndarray] = []
    for _share, color in ranked:
        distinct = all(np.linalg.norm(color - other) > 0.12 for other in picked)
        if len(picked) < 3 and distinct and chroma(color) >= 0.55 * strongest:
            picked.append(color)
    return _blend(_spread([_shade(color, color[0], 1.35) for color in picked], 0.5, 0.78))


def _contrast(colors: list[tuple[float, np.ndarray]]) -> ThemeColors:
    lit = [item for item in colors if item[1][0] >= DARK] or colors[:1]
    best, pair = 0.0, None
    for index, (share, color) in enumerate(lit):
        for other_share, other in lit[index + 1:]:
            # Mostly hue: light and dark of one hue is Album's job.
            apart = np.linalg.norm((color - other) * (0.4, 3.0, 3.0))
            score = apart * min(share, other_share) ** 0.25
            if score > best:
                best, pair = score, (color, other)
    if pair is None or np.linalg.norm((pair[0] - pair[1])[1:]) < GRAY:
        # One hue, or none: its deep shade against near-white.
        color = max(lit, key=lambda item: chroma(item[1]) + item[0] * 0.01)[1]
        low, high = _shade(color, 0.45, 1.2), _shade(color, 0.95, 0.3)
    else:
        low, high = sorted(pair, key=lambda color: color[0])
        low = _shade(low, max(0.5, low[0]), 1.2)
        high = _shade(high, max(0.72, high[0]), 1.2)
    return _blend([low, low, high, high], [0.0, 0.3, 0.7, 1.0])


def _skyline(colors: list[tuple[float, np.ndarray]]) -> ThemeColors:
    lit = sorted(
        (item for item in colors if item[1][0] >= DARK),
        key=lambda item: -item[0] ** 0.5 * (chroma(item[1]) + 0.03),
    )[:5]
    left = [
        (share, _shade(color, min(max(color[0], 0.55), 0.85), 1.15))
        for share, color in lit or colors[:1]
    ]
    if len(left) == 1:
        color = left[0][1]
        return _blend([_shade(color, 0.5), _shade(color, 0.8), _shade(color, 0.5)])
    # From one end of the colors to the other, always to the nearest one left.
    path = [left.pop(max(range(len(left)), key=lambda index: sum(
        np.linalg.norm(left[index][1] - other) for _share, other in left)))]
    while left:
        path.append(left.pop(min(
            range(len(left)), key=lambda index: np.linalg.norm(left[index][1] - path[-1][1]))))
    return _blend([color for _share, color in path], _places([share for share, _color in path]))


def album_themes(rgb: bytes) -> dict[str, ThemeColors]:
    """Every album theme's colors, by theme name."""
    colors = cover_colors(rgb)
    return {
        "album": _album(colors),
        "album_vivid": _vivid(colors),
        "album_contrast": _contrast(colors),
        "album_skyline": _skyline(colors),
    }


__all__ = ["ThemeColors", "album_themes", "chroma", "cover_colors", "to_lab", "to_rgb"]
