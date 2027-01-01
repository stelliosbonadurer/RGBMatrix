"""A clock that sound moves, so a pipeline gives the same result at any speed.

The panel code reads ``time.monotonic`` and ``time.perf_counter`` for smoothing, auto
level, and themes, often as a default argument bound at import. So ``install`` must run
before that code is imported. The real clocks stay here, for measuring cost.
"""

from __future__ import annotations

import random
import time

import numpy as np

real_perf_counter = time.perf_counter
_START = 1_000.0


class SoundClock:
    """Seconds of sound heard so far, for everything that asks for the time."""

    def __init__(self) -> None:
        self.now = _START
        self._origin = _START

    def restart(self) -> None:
        """Begin another run. Time never goes back for anything left from the last one."""
        self._origin = self.now = self.now + 1.0

    def set_elapsed(self, seconds: float) -> None:
        self.now = self._origin + seconds

    def seconds(self) -> float:
        return self.now

    def nanoseconds(self) -> int:
        return int(self.now * 1e9)


CLOCK = SoundClock()
_real_default_rng = np.random.default_rng
_installed = False


def _seeded_rng(seed: object = None) -> np.random.Generator:
    return _real_default_rng(12345 if seed is None else seed)


def install() -> SoundClock:
    """Put the sound clock in place of the process's own."""
    global _installed
    if not _installed:
        time.monotonic = time.perf_counter = CLOCK.seconds  # type: ignore[assignment]
        time.monotonic_ns = time.perf_counter_ns = CLOCK.nanoseconds  # type: ignore[assignment]
        np.random.default_rng = _seeded_rng  # type: ignore[assignment]
        _installed = True
    return CLOCK


def restart() -> SoundClock:
    """Same clock start and same random numbers for every run."""
    CLOCK.restart()
    random.seed(12345)
    np.random.seed(12345)
    return CLOCK
