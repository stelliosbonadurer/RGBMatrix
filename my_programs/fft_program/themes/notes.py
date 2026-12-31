"""Themes that color by the 12 notes (ADR-0014).

Each note has one hue. They go round the circle of fifths, not up the keyboard: a fifth is
what a chord and a note's loudest overtone (its third partial) have in common, so what
sounds together gets neighboring hues. ``core/note_colors.py`` works out the two that
follow the music.

No NumPy here: the web service imports this package.
"""
from typing import Any, Tuple

from .base import BaseTheme
from .live import LUT_SIZE, OVERFLOW_LAYERS, LiveTheme, RGB, Table

# Each note's place on the circle of fifths is its number of semitones times 7, modulo 12.
FIFTHS = tuple(note * 7 % 12 for note in range(12))
# Full colors, about equally different from their neighbors (OKLab), from C round to F.
CIRCLE_COLORS: Tuple[RGB, ...] = (
    (255, 0, 0), (255, 140, 0), (255, 216, 0), (187, 255, 0),  # C G D A
    (0, 255, 129), (0, 249, 255), (0, 184, 255), (0, 115, 255),  # E B F# C#
    (30, 0, 255), (139, 0, 255), (229, 0, 255), (255, 0, 168),  # G# D# A# F
)
NOTE_COLORS: Tuple[RGB, ...] = tuple(CIRCLE_COLORS[place] for place in FIFTHS)  # C to B
OVERFLOW_WHITE = (0.0, 0.35, 0.65)  # how far each overflow layer goes toward white


class NotesTheme(LiveTheme):
    """The hue of the strongest note playing now, dark to bright up the bars."""

    name = "notes"
    description = "The color of the strongest note playing now; near ties blend"
    category = "notes"
    badge_stops = ((0.0, (127, 0, 0)), (0.34, (255, 140, 0)), (0.67, (0, 200, 110)), (1.0, (0, 130, 255)))

    def _tables(self, colors: Any) -> Tuple[Table, ...]:
        boost = self.brightness_boost
        return tuple(
            tuple((min(255, int(r * boost)), min(255, int(g * boost)), min(255, int(b * boost)))
                  for r, g, b in table)
            for table in colors
        )


class NotesChordTheme(NotesTheme):
    """Every note playing now, side by side; louder ones are wider."""

    name = "notes_chord"
    description = "Each note playing now in its own color, side by side; louder ones are wider"
    gradient_axis = "column"
    by_column = True
    badge_stops = ((0.0, (255, 0, 0)), (0.35, (255, 0, 0)), (0.45, (255, 140, 0)),
                   (0.65, (255, 140, 0)), (0.75, (0, 255, 129)), (1.0, (0, 255, 129)))


def _each_note(index: int) -> int:
    """The note at a table index, for the bars ``core.notes.note_columns`` places on 64."""
    # A bar's column c looks up c * 63 // 64, which is c - 1; the first bar is at column 2.
    return min(11, max(0, (index + 1 - 2) // 5))


class NotesEachTheme(BaseTheme):
    """Every note's own color in its place, C to B, for bars that show notes."""

    name = "notes_each"
    description = "The 12 note colors left to right, C to B, for bars that show notes"
    category = "notes"
    gradient_axis = "column"
    badge_stops = tuple((note / 11, color) for note, color in enumerate(NOTE_COLORS))

    def __init__(self, brightness_boost: float = 1.0):
        super().__init__(brightness_boost=brightness_boost)
        self._layers = tuple(
            tuple(
                self._apply_brightness(*(c + (255 - c) * white for c in NOTE_COLORS[_each_note(i)]))
                for i in range(LUT_SIZE)
            )
            for white in OVERFLOW_WHITE
        )

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> RGB:
        return self.get_overflow_color(0, height_ratio, column_ratio)

    def get_overflow_color(
        self,
        layer: int,
        height_ratio: float,
        column_ratio: float = 0.0,
        frame: int = 0,
        bar_ratio: float = 0.0,
    ) -> RGB:
        # ``not ratio > 0`` also catches NaN.
        ratio = 0.0 if not column_ratio > 0.0 else min(1.0, column_ratio)
        return self._layers[min(max(layer, 0), OVERFLOW_LAYERS)][int(ratio * (LUT_SIZE - 1))]


LIVE_NOTE_THEMES = (NotesTheme, NotesChordTheme)
NOTE_THEMES = (*LIVE_NOTE_THEMES, NotesEachTheme)

__all__ = [
    "CIRCLE_COLORS", "FIFTHS", "LIVE_NOTE_THEMES", "NOTE_COLORS", "NOTE_THEMES",
    "NotesChordTheme", "NotesEachTheme", "NotesTheme", "OVERFLOW_WHITE",
]
