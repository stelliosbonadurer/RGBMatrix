"""The Life-like grid engine: a wrapping NumPy step over preallocated buffers.

Hot path (A10). The board is copied into a padded buffer whose border holds the
opposite edges (wrapping). The padded buffer is also read as one flat run of
``(height + 2) * (width + 2)`` cells; in that run a cell's eight neighbors sit at
fixed offsets, so neighbor counts, the table index, and the lookup are all
operations on contiguous 1-D slices, over ``height`` rows of ``width + 2`` cells
(the two extra cells per row are padding, computed and then ignored). Strided 2-D
slices would make NumPy allocate an ~8 KB iterator buffer per call.

``np.take`` needs an ``intp`` index, so the ``uint8`` index is cast into a
preallocated ``intp`` buffer first (otherwise ``take`` copies 32 KB per call). The
next board is copied from the padded-width result into a history slot. A step's
scratch memory stays under 2 KB, less than one board (pinned by a tracemalloc test).
"""

from __future__ import annotations

import numpy as np

from .history import DEFAULT_CAPACITY, HistoryRing
from .rules import LifeRule

# A NumPy scalar: a Python int here costs a ~1 KB cast buffer per step.
_NINE = np.uint8(9)


class LifeEngine:
    __slots__ = (
        "history",
        "_rule",
        "_table",
        "_padded",
        "_neighbor_views",
        "_center",
        "_counts",
        "_index",
        "_wide_index",
        "_next",
        "_next_board",
        "_changed",
    )

    def __init__(
        self,
        rule: LifeRule,
        board: np.ndarray,
        history_capacity: int = DEFAULT_CAPACITY,
    ) -> None:
        height, width = board.shape
        self.history = HistoryRing(height, width, history_capacity)
        self.history.reset(board)
        self._rule = rule
        self._table = rule.table()

        row = width + 2
        cells = height * row
        first = row + 1  # flat position of board cell (0, 0) in the padded buffer
        # Two spare cells let the last row's lower-right neighbor slice stay in bounds.
        flat = np.zeros((height + 2) * row + 2, dtype=np.uint8)
        self._padded = flat[: (height + 2) * row].reshape(height + 2, row)
        offsets = (-row - 1, -row, -row + 1, -1, 1, row - 1, row, row + 1)
        self._neighbor_views = tuple(flat[first + o : first + o + cells] for o in offsets)
        self._center = flat[first : first + cells]
        self._counts = np.zeros(cells, dtype=np.uint8)
        self._index = np.zeros(cells, dtype=np.uint8)
        self._wide_index = np.zeros(cells, dtype=np.intp)
        self._next = np.zeros(cells, dtype=np.uint8)
        self._next_board = self._next.reshape(height, row)[:, :width]
        self._changed = np.zeros((height, width), dtype=bool)

    @property
    def rule(self) -> LifeRule:
        return self._rule

    @property
    def generation(self) -> int:
        """The current entry's generation; an edit keeps the one it edited (D-023)."""
        return self.history.current_generation

    @property
    def edited(self) -> bool:
        return self.history.current_edited

    @property
    def board(self) -> np.ndarray:
        """The current board, a view into history; don't modify it."""
        return self.history.current

    def step(self) -> bool:
        """Advance one generation; True when it equals the one before (still board).

        After a step back, the stored next generation is replayed instead of
        recomputed.
        """
        if self.history.forward():
            return self._is_still()

        source = self.history.current
        padded = self._padded
        padded[1:-1, 1:-1] = source
        padded[0, 1:-1] = source[-1]
        padded[-1, 1:-1] = source[0]
        padded[:, 0] = padded[:, -2]
        padded[:, -1] = padded[:, 1]

        counts = self._counts
        views = self._neighbor_views
        np.add(views[0], views[1], out=counts)
        for view in views[2:]:
            np.add(counts, view, out=counts)

        index = self._index
        np.multiply(self._center, _NINE, out=index)
        np.add(index, counts, out=index)
        np.copyto(self._wide_index, index)
        # mode="clip" lets take write into ``out`` without a buffered copy.
        np.take(self._table, self._wide_index, out=self._next, mode="clip")

        target = self.history.push_slot()
        np.copyto(target, self._next_board)
        return self._unchanged(target, source)

    def step_back(self) -> bool:
        """Show the previous entry; False at the oldest kept one."""
        return self.history.back()

    def edit(self, board: np.ndarray) -> bool:
        """Make ``board`` the present as an edited entry (D-006, D-023).

        The entries after the current one are dropped; the new entry keeps the
        current generation number. An unchanged board adds nothing: False.
        """
        current = self.history.current
        if self._unchanged(board, current):
            return False
        generation = self.history.current_generation
        np.copyto(self.history.push_slot(generation, edited=True), board)
        return True

    def _is_still(self) -> bool:
        previous = self.history.previous
        if previous is None:
            return False
        return self._unchanged(self.history.current, previous)

    def _unchanged(self, board: np.ndarray, other: np.ndarray) -> bool:
        # count_nonzero, not .any(): the reduction behind .any() allocates ~5 KB.
        np.not_equal(board, other, out=self._changed)
        return np.count_nonzero(self._changed) == 0
