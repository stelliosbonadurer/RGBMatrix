"""Drums apart from held sounds, for the bars layers that listen to one of them (ADR-0024).

``SoundParts`` says how much of each of 64 bands, from 50 to 16000 Hz, is drums at the moment. It
is a small recurrent network whose numbers were learned from songs with separate tracks by
``tools/sound_parts.py`` and are in ``sound_parts_table.py``. It hears the spectra of the newest
2048 and 512 samples, which the layers' own analyses share (ADR-0012), after every 256 samples,
and only sound that already played, so it adds no delay of its own.

A layer's analysis multiplies its spectrum by ``gains``, whatever its window is. One network
serves them all. Only the analysis worker uses it, and it runs while a visible layer needs it.
"""

from __future__ import annotations

from typing import Any

import numpy as np  # type: ignore

from core.sound_parts_table import weights

EVERYTHING, DRUMS, HELD = "everything", "drums", "held"
SOUND_PARTS = (EVERYTHING, DRUMS, HELD)
STRENGTH_DEFAULT = 0.5
CUT = 3.0  # the power a band's share is raised to at full strength

STEP = 256  # samples
BANDS, LOWEST, HIGHEST = 64, 50.0, 16000.0  # of the long window, and of the answer
SHORT_BANDS, SHORT_LOWEST = 24, 100.0
LONG, SHORT = 2048, 512  # samples
LEVEL_SECONDS = 1.5  # of the loudness that the bands are measured against
REST_SECONDS = 0.5  # after a longer gap it starts over


def band_matrix(window: int, count: int, lowest: float, sample_rate: int) -> np.ndarray:
    """How much of each bin of a ``window`` long FFT is in each band."""
    bins = np.fft.rfftfreq(window, 1.0 / sample_rate)
    half, edges = bins[1] / 2, np.geomspace(lowest, HIGHEST, count + 1)
    upper = np.minimum((bins + half)[:, None], edges[1:])
    lower = np.maximum((bins - half)[:, None], edges[:-1])
    return (np.clip(upper - lower, 0.0, None) / bins[1]).astype(np.float32)


def _sigmoid(values: np.ndarray) -> np.ndarray:
    np.negative(values, out=values)
    np.exp(values, out=values)
    values += 1.0
    return np.reciprocal(values, out=values)


class SoundParts:
    """The share of drums in each band, one step of sound after the other.

    Each step allocates a few arrays of at most 176 values, and ``gains`` two of a spectrum's
    length for each part and strength in use. The network's state is one fixed array.
    """

    def __init__(self, sample_rate: int, callback_size: int, fft_size: int) -> None:
        if fft_size % LONG:
            raise ValueError(f"drums and held sounds need an FFT of a multiple of {LONG} points")
        self._callback_size = callback_size
        self._step_seconds = STEP / sample_rate
        # Every so many bins of the padded spectrum are those of the window alone.
        self._long = slice(None, None, fft_size // LONG)
        self._short = slice(None, None, fft_size // SHORT)
        self._long_bands = band_matrix(LONG, BANDS, LOWEST, sample_rate)
        self._short_bands = band_matrix(SHORT, SHORT_BANDS, SHORT_LOWEST, sample_rate)
        self._w = weights()
        self._state = np.zeros(self._w["turn"].shape[1] // 2, dtype=np.float32)
        # Where each bin is between the middles of two bands.
        hertz = np.maximum(np.fft.rfftfreq(fft_size, 1.0 / sample_rate), 1.0)
        place = np.log(hertz / LOWEST) / np.log(HIGHEST / LOWEST) * BANDS - 0.5
        place = np.clip(place, 0.0, BANDS - 1.0)
        self._below = np.minimum(place.astype(np.intp), BANDS - 2)
        self._between = (place - self._below).astype(np.float32)
        self.share = np.full(BANDS, 0.5, dtype=np.float32)  # of the power that is drums
        self._gains: dict[tuple[str, float], np.ndarray] = {}
        self._step = -1
        self._level: float | None = None
        self._last = (self.share, self.share)

    def due(self, count: int) -> bool:
        """Whether another step of sound is there, after ``count`` capture blocks."""
        return count * self._callback_size // STEP > self._step

    def hear(self, spectra: Any, count: int) -> None:
        """Take the newest samples' spectra (``core/layer_analysis.SharedSpectra``)."""
        step = count * self._callback_size // STEP
        seconds = (step - self._step) * self._step_seconds
        if self._step < 0 or seconds > REST_SECONDS:
            self._level = None
        self._step = step
        long, short = spectra.spectrum(LONG)[self._long], spectra.spectrum(SHORT)[self._short]
        self._hear_bands(
            (long.real**2 + long.imag**2).astype(np.float32) @ self._long_bands,
            (short.real**2 + short.imag**2).astype(np.float32) @ self._short_bands,
            seconds,
        )

    def _hear_bands(self, long: np.ndarray, short: np.ndarray, seconds: float) -> None:
        long, short = np.log10(long + 1e-7), np.log10(short + 1e-8)
        level = float(long.mean())
        if self._level is None:
            self._level, self._last = level, (long, short)
            self._state[:] = 0.0
        else:
            self._level += (level - self._level) * min(1.0, seconds / LEVEL_SECONDS)
        w, state, half = self._w, self._state, len(self._state)
        heard = np.concatenate((
            long - self._level, short - self._level, (long - self._last[0]) * 2.0, (short - self._last[1]) * 2.0,
        )).astype(np.float32, copy=False)
        self._last = long, short
        new = np.tanh(heard @ w["enter"] + w["enter_add"])
        both = np.concatenate((new, state))
        # One step of a gated recurrent unit.
        turn = _sigmoid(both @ w["turn"] + w["turn_add"])
        reset, keep = turn[:half], turn[half:]
        other = np.tanh(new @ w["new"] + w["new_add"] + reset * (state @ w["old"] + w["old_add"]))
        state += (1.0 - keep) * (other - state)
        both[half:] = state
        self.share = _sigmoid(both @ w["leave"] + w["leave_add"])
        self._gains.clear()

    def gains(self, part: str, cut: float) -> np.ndarray:
        """What to multiply each bin's magnitude by, to leave only ``part``."""
        gains = self._gains.get((part, cut))
        if gains is None:
            share = self.share if part == DRUMS else 1.0 - self.share
            bands = share ** np.float32(cut / 2.0)  # of a power, for a magnitude
            gains = np.diff(bands)[self._below]
            gains *= self._between
            gains += bands[self._below]
            self._gains[part, cut] = gains
        return gains


__all__ = ["DRUMS", "EVERYTHING", "HELD", "SOUND_PARTS", "STEP", "STRENGTH_DEFAULT", "CUT", "SoundParts"]
