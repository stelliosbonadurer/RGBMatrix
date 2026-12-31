"""The 12 notes, C to B, in a spectrum: a pitch-class profile, or chroma (ADR-0013).

Every peak of the spectrum is one partial of some note. Its frequency is interpolated
between bins, which places a lone low note right even where a semitone is narrower than a
bin; its nearest note in equal temperament (A4 = 440 Hz) gets its energy, whatever the
octave. Reading peaks, not all bins, keeps a loud note's skirts out of its neighbors.

``NoteMap.read`` is the reusable part: 12 values in the spectrum's own units, for anything
that wants to know which notes sound. ``NoteMap.fill`` draws them as bars across the
columns; with 12 columns it is one value per column, so a 12-bin projection with the
``notes`` scale hands any layer the bare values.
"""

from __future__ import annotations

import math

import numpy as np  # type: ignore

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
NOTE_COUNT = len(NOTE_NAMES)
A4_HZ = 440.0
_A = NOTE_NAMES.index("A")
# Partials above this count less, by 6 dB an octave: up there most are overtones, which
# belong to other notes than the one played (the third partial is a fifth up).
OVERTONES_FROM_HZ = 1000.0
_TINY = 1e-9  # added before a logarithm; a full-scale sine reads hundreds or more


def note_columns(columns: int) -> tuple[np.ndarray, np.ndarray]:
    """The columns that 12 equal, centered bars light, and the note each one shows.

    A dark column divides the bars when each has room for it.
    """

    pitch = columns // NOTE_COUNT
    if pitch < 1:
        raise ValueError(f"notes need at least {NOTE_COUNT} columns")
    wide = pitch - 1 if pitch >= 4 else pitch
    start = (columns - (NOTE_COUNT * pitch - (pitch - wide))) // 2
    note = np.repeat(np.arange(NOTE_COUNT), wide)
    lit = start + note * pitch + np.tile(np.arange(wide), NOTE_COUNT)
    for array in (lit, note):
        array.flags.writeable = False
    return lit, note


class NoteMap:
    """Compiled for one range and column count; the analysis worker calls it.

    Each read allocates arrays as long as the number of peaks in the range (tens to a few
    hundred), as the FFT before it allocates its result.
    """

    def __init__(
        self, sample_rate: int, fft_size: int, min_freq: float, max_freq: float, columns: int
    ) -> None:
        self._bin_hz = sample_rate / fft_size
        # A peak needs a bin on each side.
        self._first = max(1, math.ceil(min_freq / self._bin_hz))
        last = max(self._first, min(fft_size // 2 - 1, math.floor(max_freq / self._bin_hz)))
        count = last - self._first + 1
        self._span = slice(self._first - 1, last + 2)
        self._peak = np.zeros(count, np.bool_)
        self._falls = np.zeros(count, np.bool_)
        self.lit, self._note_of_lit = note_columns(columns)

    def read(self, magnitudes: np.ndarray) -> np.ndarray:
        """Each note's level, C first: the root of its partials' summed squares."""

        bins = magnitudes[self._span]
        np.greater(bins[1:-1], bins[:-2], out=self._peak)
        np.greater_equal(bins[1:-1], bins[2:], out=self._falls)
        np.logical_and(self._peak, self._falls, out=self._peak)
        at = np.flatnonzero(self._peak)
        if not len(at):
            return np.zeros(NOTE_COUNT)
        # A parabola through the logs of the peak and its neighbors.
        left, top, right = (np.log(bins[at + side] + _TINY) for side in range(3))
        shift = 0.5 * (left - right) / (left - 2.0 * top + right)
        level = np.exp(top - 0.25 * (left - right) * shift)
        hertz = (self._first + at + shift) * self._bin_hz
        level *= np.minimum(1.0, OVERTONES_FROM_HZ / hertz)
        semitones = np.rint(NOTE_COUNT * np.log2(hertz / A4_HZ)).astype(np.int64)
        note = (semitones + _A) % NOTE_COUNT
        return np.sqrt(np.bincount(note, weights=level * level, minlength=NOTE_COUNT))

    def fill(self, magnitudes: np.ndarray, destination: np.ndarray) -> None:
        """Set the lit columns to their notes' levels; the others are left alone."""

        destination[self.lit] = self.read(magnitudes)[self._note_of_lit]


__all__ = ["NOTE_COUNT", "NOTE_NAMES", "NoteMap", "note_columns"]
