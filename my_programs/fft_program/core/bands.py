"""The level of a few chosen frequency ranges, which may overlap or leave gaps (ADR-0026).

Bars divide one range into neighbors; here each range has its own two ends. A level is the
band energy of its range, so how wide the range is doesn't water down what sounds in it.
"""

from __future__ import annotations

from collections.abc import Sequence
import math

import numpy as np  # type: ignore

Band = tuple[float, float]  # the lowest frequency that counts, and the first above that doesn't


class BandMap:
    """Compiled for some ranges; the analysis worker calls it."""

    def __init__(self, sample_rate: int, fft_size: int, bands: Sequence[Band]) -> None:
        bin_hz = sample_rate / fft_size
        self._spans = tuple(
            slice(math.ceil(low / bin_hz), math.ceil(high / bin_hz)) for low, high in bands)
        # A range too narrow to hold a bin always reads 0.
        self.lit = np.array(
            [at for at, span in enumerate(self._spans) if span.stop > span.start], np.int64)
        self.lit.flags.writeable = False

    def fill(self, magnitudes: np.ndarray, destination: np.ndarray) -> None:
        """Each range's ``sqrt(Σ|X|²)``, in the spectrum's raw units. Allocates nothing."""
        for at, span in enumerate(self._spans):
            bins = magnitudes[span]
            destination[at] = math.sqrt(np.dot(bins, bins))


__all__ = ["Band", "BandMap"]
