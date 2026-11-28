"""Live per-bar level meter for one projection (fft-frequency-projection D-016).

The analysis worker feeds each frame's aggregated bars, before the floor is
subtracted, into the projection's :class:`LevelMeter`, but only while a reader has
asked within the last :data:`ARM_SECONDS`. Unarmed, the worker pays one attribute
check. Armed, it adds one ``np.maximum``, one ``np.add``, one ``time.monotonic()``,
and this meter's lock, the one wait shared with the reader. The buffers are
allocated once with the meter and keep their identity.

The runtime ``levels`` operation reads on the control listener thread: each read
returns the window since the last read and starts a new one. :func:`level_bars`
converts a window to dBFS in the noise floor's units.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Callable, Optional

import numpy as np  # type: ignore

# A read keeps the meter armed this long; a page polling at 4 Hz keeps it armed.
ARM_SECONDS = 2.0
# Readings below this report as this: the floor graph's bottom and the floor's own
# lower clamp (D-015). Digital silence would otherwise be minus infinity.
LEVEL_FLOOR_DBFS = -120.0


class LevelMeter:
    """Peak and running sum of one projection's pre-floor bars since the last read."""

    __slots__ = ("armed", "_peak", "_sum", "_count", "_deadline", "_lock", "_clock",
                 "_arm_seconds")

    def __init__(
        self,
        num_bars: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        arm_seconds: float = ARM_SECONDS,
    ) -> None:
        # Read without the lock by the worker as its one unarmed check; a stale
        # read costs at most one frame in or out of a window.
        self.armed = False
        self._peak = np.zeros(num_bars, dtype=np.float32)
        self._sum = np.zeros(num_bars, dtype=np.float32)
        self._count = 0
        self._deadline = 0.0
        self._lock = threading.Lock()
        self._clock = clock
        self._arm_seconds = float(arm_seconds)

    def accumulate(self, bars: np.ndarray) -> None:
        """Add one frame of pre-floor bars (worker thread; call only when armed)."""
        with self._lock:
            if not self.armed:
                return
            if self._clock() > self._deadline:
                # No read for ARM_SECONDS: stop until the next one.
                self.armed = False
                return
            np.maximum(self._peak, bars, out=self._peak)
            np.add(self._sum, bars, out=self._sum)
            self._count += 1

    def read(self) -> tuple[np.ndarray, np.ndarray, int]:
        """Return copies of ``(peak, sum, frames)`` and start a new window.

        A window the meter stopped filling (it disarmed, or nothing fed it before
        the deadline) is discarded and reads as zero frames, so a read after a
        quiet spell never returns stale levels. Every read arms the meter.
        """
        with self._lock:
            now = self._clock()
            fresh = self.armed and now <= self._deadline
            count = self._count if fresh else 0
            peak = self._peak.copy()
            total = self._sum.copy()
            self._peak.fill(0)
            self._sum.fill(0)
            self._count = 0
            self._deadline = now + self._arm_seconds
            self.armed = True
        return peak, total, count


def _dbfs(raw: float, scale: float) -> float:
    value = raw * scale
    if not value > 0:
        return LEVEL_FLOOR_DBFS
    return round(max(20.0 * math.log10(value), LEVEL_FLOOR_DBFS), 1)


def level_bars(
    peak: np.ndarray,
    total: np.ndarray,
    count: int,
    bin_indices: tuple[np.ndarray, ...],
    scale: float,
) -> list[Optional[dict[str, float]]]:
    """Convert one window to ``{peak, mean}`` dBFS per bar, ``None`` for empty bars.

    ``scale`` is the plan's ``spectrum_scale``, so a bar reads in the same dBFS as
    its noise floor: a raw level of ``raw_noise_floor(x, scale)`` reads ``x``. With
    no frames in the window every bar is ``None``.
    """
    bars: list[Optional[dict[str, float]]] = []
    for index, indices in enumerate(bin_indices):
        if count <= 0 or len(indices) == 0:
            bars.append(None)
            continue
        bars.append({
            "peak": _dbfs(float(peak[index]), scale),
            "mean": _dbfs(float(total[index]) / count, scale),
        })
    return bars


__all__ = ["ARM_SECONDS", "LEVEL_FLOOR_DBFS", "LevelMeter", "level_bars"]
