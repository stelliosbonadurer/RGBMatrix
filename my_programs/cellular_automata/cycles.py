"""Repeating-board detection for random starts (cellular-automata follow-up to D-004).

A random run that falls into a loop (Brian's Brain spaceships circling the wrapping
board, Life's blinking leftovers) restarts with a new seed once the loop has played
``REPEATS`` times. :class:`CycleWatch` fingerprints each generation (the board, and
Langton's ants) and reports the loop's period once the last ``REPEATS`` periods were
identical. Loops up to ``MAX_PERIOD`` generations are caught; a still board (period
1) is the runner's own check and is never reported here.

:func:`next_seed` derives each restart's seed from the run's first seed, so the same
seed still gives the same run, restarts included.
"""

from __future__ import annotations

import hashlib

import numpy as np

REPEATS = 3
MAX_PERIOD = 333  # REPEATS laps of it fit in the 1,000-generation history
SEED_LIMIT = 2**32


def next_seed(first_seed: int, restart: int) -> int:
    """The seed of restart number ``restart`` (1, 2, ...) of a run first seeded ``first_seed``."""
    return int(np.random.default_rng([first_seed, restart]).integers(SEED_LIMIT))


class CycleWatch:
    """Feed it every generation with :meth:`notice`; :meth:`reset` after an edit,
    a step back, or a restart, since the history it learned no longer leads here."""

    def __init__(self, repeats: int = REPEATS, max_period: int = MAX_PERIOD) -> None:
        if repeats < 2 or max_period < 2:
            raise ValueError("repeats and max_period must be at least 2")
        self.repeats = repeats
        self.max_period = max_period
        # Enough fingerprints to check `repeats` laps of the longest loop.
        self._size = repeats * max_period
        self._ring: list[bytes | None] = [None] * self._size
        self.reset()

    def reset(self) -> None:
        for index in range(self._size):
            self._ring[index] = None
        self._seen: dict[bytes, int] = {}
        self._count = 0
        self.period: int | None = None
        self._streak = 0

    def _at(self, index: int) -> bytes | None:
        """Generation ``index``'s fingerprint while it is still kept."""
        if index < 0 or index < self._count - self._size:
            return None
        return self._ring[index % self._size]

    def notice(self, board: np.ndarray, ants: np.ndarray | None = None) -> int | None:
        """Record a generation; the loop's period once it has played ``repeats``
        times in a row, else None."""
        digest = hashlib.blake2b(np.ascontiguousarray(board), digest_size=16)
        if ants is not None and len(ants):
            digest.update(np.ascontiguousarray(ants))
        key = digest.digest()
        now = self._count
        last = self._seen.get(key)
        # The shortest loop ending here: back to this board's latest showing.
        period = now - last if last is not None and 2 <= now - last <= self.max_period else None
        slot = now % self._size
        dropped = self._ring[slot]
        if dropped is not None and self._seen.get(dropped) == now - self._size:
            del self._seen[dropped]
        self._ring[slot] = key
        self._seen[key] = now
        self._count += 1
        needed = (self.repeats - 1) * period if period else 0
        if period is None:
            self._streak = 0
        elif period == self.period:
            self._streak += 1
        else:
            # A new loop length: count how far back it already held.
            streak = 1
            while streak < needed:
                earlier = self._at(now - streak)
                if earlier is None or earlier != self._at(now - streak - period):
                    break
                streak += 1
            self._streak = streak
        self.period = period
        # Played `repeats` times: each of the last (repeats - 1) laps matches the one before.
        if period is not None and self._streak >= needed:
            return period
        return None
