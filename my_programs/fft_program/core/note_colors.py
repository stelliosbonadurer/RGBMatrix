"""The colors of the notes playing now, for the themes in ``themes/notes.py`` (ADR-0014).

One ``NoteColors`` serves all the layers of a plan. At most every ``STEP_SECONDS`` it reads
the 12-value notes view (ADR-0013) and moves its colors toward what sounds; the frames
between only compare a time. Without a clear note it keeps the last colors.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

import numpy as np

from core.analysis_plan import FREQUENCY_SCALE_NOTES
from core.layer_analysis import SHARED, layer_analysis
from core.notes import NOTE_COUNT
from core.sound_parts import EVERYTHING
from themes.live import LUT_SIZE
from themes.notes import CIRCLE_COLORS, FIFTHS, OVERFLOW_WHITE

STEP_SECONDS = 1 / 30
SETTLE_SECONDS = 0.15  # time constant toward a new color
# The one hue weighs each note's energy to this power, so the strongest decides and only
# near ties blend. A plain mean gave every chord of a key much the same color.
STRONGEST = 3
# Of the notes together, 0 to 1: a lone note is 1, all 12 alike (a drum) are 0.
CLEAR_ENOUGH = 0.15
DARKEST = 0.5  # at the foot of the bars, for the theme with one hue
EDGE_COLUMNS = 3.0  # half the width of the blend between two notes side by side
# What the reading hears. The floor is low because a layer's own hides its bars anyway.
_READING = {
    "min_freq": 80.0, "max_freq": 2000.0, "noise_floor_dbfs": -80.0, "aggregation": "mean",
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "frequency_scale": FREQUENCY_SCALE_NOTES,
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}

_CIRCLE = np.array(CIRCLE_COLORS, dtype=np.float64)
_NOTE_AT_PLACE = np.argsort(FIFTHS)  # the note at each place of the circle
_TURN = 2.0 * np.pi * np.arange(NOTE_COUNT) / NOTE_COUNT
_TO_CIRCLE = np.stack((np.cos(_TURN), np.sin(_TURN)))
_SHADES = np.linspace(DARKEST, 1.0, LUT_SIZE)[:, None]
_LEFT = np.maximum(0.0, np.arange(LUT_SIZE) + 0.5 - EDGE_COLUMNS) / LUT_SIZE
_RIGHT = np.minimum(LUT_SIZE, np.arange(LUT_SIZE) + 0.5 + EDGE_COLUMNS) / LUT_SIZE


def _layers(table: np.ndarray) -> list[list[list[float]]]:
    """The bars' table and the overflow layers', which go toward white."""
    return [(table + (255.0 - table) * white).tolist() for white in OVERFLOW_WHITE]


def shares_of(levels: np.ndarray) -> np.ndarray | None:
    """Each note's part of the energy, in circle order; None in silence."""
    power = np.square(levels[_NOTE_AT_PLACE], dtype=np.float64)
    total = power.sum()
    return power / total if total > 0.0 else None


def blended_hue(shares: np.ndarray) -> np.ndarray | None:
    """The strongest note's color, or between near ties; None when they point no one way."""
    weights = shares**STRONGEST
    x, y = _TO_CIRCLE @ (weights / weights.sum())
    if math.hypot(x, y) < CLEAR_ENOUGH:
        return None
    place = math.atan2(y, x) / (2.0 * math.pi) * NOTE_COUNT % NOTE_COUNT
    first = int(place) % NOTE_COUNT
    return _CIRCLE[first] + (_CIRCLE[(first + 1) % NOTE_COUNT] - _CIRCLE[first]) * (place - int(place))


def side_by_side(shares: np.ndarray) -> np.ndarray:
    """A color per column: each note as wide as its share, with soft edges."""
    edges = np.concatenate(((0.0,), np.cumsum(shares)))
    edges /= edges[-1]
    # The running sum of the bands' colors: the mean over any span is a difference.
    total = np.concatenate((np.zeros((1, 3)), np.cumsum(np.diff(edges)[:, None] * _CIRCLE, axis=0)))
    # A note without sound has no width, so np.interp may take either of its equal ends.
    sums = [np.interp(_RIGHT, edges, total[:, c]) - np.interp(_LEFT, edges, total[:, c])
            for c in range(3)]
    return np.stack(sums, axis=1) / (_RIGHT - _LEFT)[:, None]


class NoteColors:
    """Follows one notes view; the render thread calls it."""

    def __init__(self, view: Any) -> None:
        self._view = view
        self._next = -math.inf
        self._last = 0.0
        self._hue: np.ndarray | None = None
        self._shares: np.ndarray | None = None
        self._colors: Mapping[str, Any] | None = None
        self._fresh = False  # heard since the colors were made

    def adopt(self, previous: "NoteColors") -> None:
        """Go on from the previous plan's colors, so an edit doesn't restart them."""
        self._next, self._last = previous._next, previous._last
        self._hue, self._shares = previous._hue, previous._shares
        self._colors, self._fresh = previous._colors, previous._fresh

    @property
    def hue(self) -> tuple[int, int, int] | None:
        """The one color of the strongest note, as last heard."""
        return None if self._hue is None else tuple(map(int, self._hue))  # type: ignore[return-value]

    def update(self, now: float) -> Mapping[str, Any] | None:
        """The colors by theme name; the same object while they don't change."""
        self.listen(now)
        if self._fresh and self._hue is not None and self._shares is not None:
            self._fresh = False
            self._colors = {
                "notes": _layers(self._hue * _SHADES),
                "notes_chord": _layers(side_by_side(self._shares)),
            }
        return self._colors

    def listen(self, now: float) -> None:
        """Take the next reading when it is due. Enough for ``hue``."""
        if now < self._next:
            return
        elapsed = min(0.25, now - self._last)
        self._last, self._next = now, now + STEP_SECONDS
        levels = self._view.get_fft_magnitudes()
        if levels is None:
            return
        try:
            shares = shares_of(levels)
        finally:
            self._view.release_fft_magnitudes()
        if shares is None:
            return
        hue = blended_hue(shares)
        if hue is None:
            return
        if self._hue is None or self._shares is None:
            self._hue, self._shares = hue, shares
        else:
            part = 1.0 - math.exp(-elapsed / SETTLE_SECONDS)
            self._hue = self._hue + (hue - self._hue) * part
            self._shares = self._shares + (shares - self._shares) * part
        self._fresh = True


def note_colors_for(registry: Any, definition: Any, audio: Any) -> NoteColors:
    """The colors for one plan's visible layers; its view lasts as long as the plan."""
    analysis = layer_analysis({
        "analysis_method": SHARED, "frequency_scale": FREQUENCY_SCALE_NOTES,
        "sound_part": EVERYTHING, "sound_part_strength": 0.0,
    }, audio)
    return NoteColors(registry.resolve_projection(
        definition, _READING, analysis, columns=NOTE_COUNT, reader="note colors"))


__all__ = ["NoteColors", "blended_hue", "note_colors_for", "shares_of", "side_by_side"]
