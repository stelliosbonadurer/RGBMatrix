"""One spectrum whose window length depends on frequency (the per_frequency method).

A bin's window holds ``cycles`` periods of that bin's frequency, within
``WINDOW_SIZES``: long windows tell bass notes apart, short ones react quickly in the
treble. Each size is one Hann-windowed, zero-padded FFT of the newest samples, and a bin
whose length falls between two sizes blends them. A sliding DFT with a window per
frequency would give the same values; the FFTs serve every layer's bars at once.

The result is in the raw units of the longest window, so the projections' plans, noise
floors, and weights apply to it unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np  # type: ignore

from core.analysis_plan import band_energy_scale, spectrum_scale

WINDOW_SIZES = (512, 1024, 2048, 4096, 8192)
LONGEST_WINDOW = WINDOW_SIZES[-1]


@dataclass(frozen=True, slots=True)
class _Stage:
    """One window size: where it is used, and its share of each bin there."""

    size: int
    window: np.ndarray
    windowed: np.ndarray  # reused every analysis
    bins: slice
    amplitude: np.ndarray  # blend times the gain that keeps a sine's peak
    power: np.ndarray  # blend times the gain that keeps a sine's energy


class FrequencyWindows:
    """Compiled windows and fixed buffers; only the analysis worker calls ``analyze``."""

    def __init__(self, sample_rate: int, fft_size: int, cycles: int) -> None:
        if fft_size < LONGEST_WINDOW:
            raise ValueError(f"per_frequency needs an FFT of at least {LONGEST_WINDOW} points")
        frequencies = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
        samples = cycles * sample_rate / np.maximum(frequencies, 1.0)
        position = np.log2(np.clip(samples, WINDOW_SIZES[0], LONGEST_WINDOW) / WINDOW_SIZES[0])
        longest = np.hanning(LONGEST_WINDOW)
        self._fft_size = fft_size
        self._stages: list[_Stage] = []
        for index, size in enumerate(WINDOW_SIZES):
            share = np.clip(1.0 - np.abs(position - index), 0.0, None)
            used = np.flatnonzero(share)
            if not len(used):
                continue
            window = np.hanning(size)
            bins = slice(int(used[0]), int(used[-1]) + 1)
            energy_gain = band_energy_scale(window, fft_size) / band_energy_scale(longest, fft_size)
            self._stages.append(_Stage(
                size=size,
                window=window,
                windowed=np.zeros(size),
                bins=bins,
                amplitude=share[bins] * (spectrum_scale(window) / spectrum_scale(longest)),
                power=share[bins] * energy_gain**2,
            ))
        self._amplitude = np.zeros(len(frequencies))
        self._energy = np.zeros(len(frequencies))

    def analyze(
        self, samples: np.ndarray | None, energy: bool, spectra: Any = None
    ) -> tuple[np.ndarray, np.ndarray]:
        """The newest samples' spectrum for mean and max bars, and for band energy ones.

        They differ because a shorter window spreads a tone over more bins: the first
        keeps the tone's peak, the second its total. The second is zero unless
        ``energy``. Each FFT allocates its result, as the one-window path's does.
        ``spectra`` (core/layer_analysis.SharedSpectra) has them already made, or makes
        them for other analyses to share.
        """

        self._amplitude.fill(0.0)
        self._energy.fill(0.0)
        for stage in self._stages:
            if spectra is not None:
                spectrum = spectra.spectrum(stage.size)
            else:
                np.multiply(samples[-stage.size:], stage.window, out=stage.windowed)
                spectrum = np.fft.rfft(stage.windowed, n=self._fft_size)
            magnitudes = np.abs(spectrum[stage.bins])
            self._amplitude[stage.bins] += magnitudes * stage.amplitude
            if energy:
                self._energy[stage.bins] += magnitudes * magnitudes * stage.power
        if energy:
            np.sqrt(self._energy, out=self._energy)
        return self._amplitude, self._energy
