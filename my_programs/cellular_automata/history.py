"""A fixed ring of the last N boards, preallocated once (D-006, D-012).

Each entry also keeps its generation number and whether it is an edit (D-023): an
edit is a new entry with the same generation as the board it edits. ``ages`` holds
each entry's age byte per cell (D-027, ``palettes``); the engine writes it.
``ants`` and ``ant_counts`` hold each entry's Langton's ants as (x, y, heading)
rows (D-042); every other automaton keeps a count of 0.
"""

from __future__ import annotations

import numpy as np

from .palettes import ALIVE_BASE
from .rule_notation import MAX_ANTS

DEFAULT_CAPACITY = 1000


class HistoryRing:
    """Boards from oldest to newest, with a cursor that can step back and forward.

    The engine writes each new generation straight into the slot ``push_slot``
    returns, so a step copies nothing. Pushing while the cursor is in the past
    discards the boards after it (D-006).
    """

    __slots__ = ("frames", "ages", "generations", "edited", "ants", "ant_counts", "_newest", "_count", "_back")

    def __init__(self, height: int, width: int, capacity: int = DEFAULT_CAPACITY) -> None:
        if capacity < 2:
            raise ValueError("history needs room for at least two boards")
        self.frames = np.zeros((capacity, height, width), dtype=np.uint8)
        self.ages = np.zeros((capacity, height, width), dtype=np.uint8)
        self.generations = np.zeros(capacity, dtype=np.int64)
        self.edited = np.zeros(capacity, dtype=bool)
        self.ants = np.zeros((capacity, MAX_ANTS, 3), dtype=np.int16)
        self.ant_counts = np.zeros(capacity, dtype=np.int16)
        self._newest = 0
        self._count = 1
        self._back = 0

    @property
    def capacity(self) -> int:
        return int(self.frames.shape[0])

    def __len__(self) -> int:
        return self._count

    def reset(self, board: np.ndarray, generation: int = 0) -> None:
        self.frames[0] = board
        # A starting board is all newborn.
        self.ages[0] = np.where(board != 0, ALIVE_BASE, 0)
        self.generations[0] = generation
        self.edited[0] = False
        self.ant_counts[0] = 0
        self._newest = 0
        self._count = 1
        self._back = 0

    @property
    def current(self) -> np.ndarray:
        return self.frames[(self._newest - self._back) % self.capacity]

    @property
    def _cursor(self) -> int:
        return (self._newest - self._back) % self.capacity

    @property
    def current_ages(self) -> np.ndarray:
        return self.ages[self._cursor]

    @property
    def current_ants(self) -> np.ndarray:
        """The current entry's ant rows, all ``MAX_ANTS`` of them; ``current_ant_count`` are used."""
        return self.ants[self._cursor]

    @property
    def current_ant_count(self) -> int:
        return int(self.ant_counts[self._cursor])

    @current_ant_count.setter
    def current_ant_count(self, count: int) -> None:
        self.ant_counts[self._cursor] = count

    @property
    def previous_ants(self) -> tuple[np.ndarray, int] | None:
        """The ants of the entry before ``current`` and their count, or None at the oldest."""
        if not self.can_back:
            return None
        slot = (self._newest - self._back - 1) % self.capacity
        return self.ants[slot], int(self.ant_counts[slot])

    def set_ants(self, ants) -> None:
        """Make ``ants`` ((x, y, heading) rows) the current entry's; ``ValueError`` past ``MAX_ANTS``."""
        if len(ants) > MAX_ANTS:
            raise ValueError(f"at most {MAX_ANTS} ants")
        slot = self._cursor
        for index, ant in enumerate(ants):
            self.ants[slot, index] = ant
        self.ant_counts[slot] = len(ants)

    @property
    def current_generation(self) -> int:
        return int(self.generations[self._cursor])

    @property
    def current_edited(self) -> bool:
        return bool(self.edited[self._cursor])

    @property
    def previous(self) -> np.ndarray | None:
        """The board before ``current``, or None at the oldest."""
        if not self.can_back:
            return None
        return self.frames[(self._newest - self._back - 1) % self.capacity]

    @property
    def can_back(self) -> bool:
        return self._back < self._count - 1

    @property
    def can_forward(self) -> bool:
        return self._back > 0

    @property
    def steps_back_available(self) -> int:
        return self._count - 1 - self._back

    def back(self) -> bool:
        if not self.can_back:
            return False
        self._back += 1
        return True

    def forward(self) -> bool:
        if not self.can_forward:
            return False
        self._back -= 1
        return True

    def push_slot(self, generation: int | None = None, edited: bool = False) -> np.ndarray:
        """Make room for a new newest board after ``current`` and return its slot.

        The entry is labeled ``generation`` (default: the current one plus 1) and
        marked ``edited`` (D-023).
        """
        if generation is None:
            generation = self.current_generation + 1
        if self._back:
            self._newest = (self._newest - self._back) % self.capacity
            self._count -= self._back
            self._back = 0
        self._newest = (self._newest + 1) % self.capacity
        self._count = min(self._count + 1, self.capacity)
        self.generations[self._newest] = generation
        self.edited[self._newest] = edited
        self.ant_counts[self._newest] = 0
        return self.frames[self._newest]
