"""The grid engine: a wrapping NumPy step over preallocated buffers.

One engine runs every 2-D automaton (D-030); the rule picks the kernel that builds
each cell's table index. Life counts live neighbors straight from the padded
board; Brian's Brain and Wireworld count a mask of state-1 cells (firing cells,
electron heads) written over the same flat buffer (D-036); the cyclic automaton
compares each neighbor with the cell's successor state.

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

Ages (D-027): each step also writes the new entry's age bytes from the previous
entry's ages and the new board, by one lookup in a 512-entry table indexed by
``alive * 256 + previous_age`` (two preallocated ``intp`` buffers). An edit uses a
second table that keeps ages instead of advancing them. Life's tables read states
0 and 1; Brian's Brain's (768 entries) give firing ``ALIVE_BASE`` and dying the byte
after it, so a cell that stopped dying starts a trail (D-031). The cyclic automaton,
Wireworld, and Langton's Ant have no age mode and skip the age step (their age
bytes stay 0).

Langton's Ant (D-041, D-042) has no neighborhood kernel: a step copies the board
and the ants into the next history entry (``np.copyto``, no allocation) and moves
each ant on Python ints read with ``.item`` (no NumPy scalars): turn by the
cell's color, advance the color, step forward with wrapping. The ants live in the
history beside the board, so stepping back restores them.

The 1-D elementary rules (D-047) scroll: a step copies rows 1.. of the board up
one row into the next history entry (``np.copyto``) and computes the bottom row,
the newest, from the old bottom row. The row goes into a preallocated buffer with
one wrapped cell at each end; ``4 * left + 2 * self + right`` is built in a
preallocated index from three fixed views of it, then looked up in the rule's
8-entry table straight into the new bottom row. An edit may change only the
newest row (D-049).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from .history import DEFAULT_CAPACITY, HistoryRing
from .palettes import ALIVE_BASE, TRAIL_GENERATIONS
from .rule_notation import BRIANS_BRAIN, CYCLIC, ELEMENTARY, LANGTONS_ANT, MAX_ANTS, WIREWORLD

# NumPy scalars: a Python int here costs a ~1 KB cast buffer per step.
_NINE = np.uint8(9)
_TWO = np.uint8(2)
_FOUR = np.uint8(4)
_ONE = np.uint8(1)
_EIGHT_BITS = np.intp(8)


def _age_tables() -> tuple[np.ndarray, np.ndarray]:
    """Next age byte by ``alive * 256 + previous``: after a step, and after an edit."""
    step = np.zeros(512, dtype=np.uint8)
    edit = np.zeros(512, dtype=np.uint8)
    for previous in range(256):
        was_alive = previous >= ALIVE_BASE
        # Dead now: a cell that just died starts its trail; a trail fades out.
        if was_alive:
            step[previous] = edit[previous] = 1
        else:
            step[previous] = previous + 1 if 0 < previous < TRAIL_GENERATIONS else 0
            edit[previous] = previous
        # Alive now: one generation older, or newborn.
        step[256 + previous] = min(previous + 1, 255) if was_alive else ALIVE_BASE
        edit[256 + previous] = previous if was_alive else ALIVE_BASE
    return step, edit


_AGE_STEP, _AGE_EDIT = _age_tables()


def _brain_age_tables() -> tuple[np.ndarray, np.ndarray]:
    """Brian's Brain's next age byte by ``state * 256 + previous`` (D-031)."""
    step = np.zeros(768, dtype=np.uint8)
    edit = np.zeros(768, dtype=np.uint8)
    for previous in range(256):
        if previous >= ALIVE_BASE:
            step[previous] = edit[previous] = 1
        else:
            step[previous] = previous + 1 if 0 < previous < TRAIL_GENERATIONS else 0
            edit[previous] = previous
        step[256 + previous] = edit[256 + previous] = ALIVE_BASE
        step[512 + previous] = edit[512 + previous] = ALIVE_BASE + 1
    return step, edit


_BRAIN_AGE_STEP, _BRAIN_AGE_EDIT = _brain_age_tables()

# Neighbor offsets as (row, column) steps: Moore, and von Neumann for cyclic.
_MOORE = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
_VON_NEUMANN = ((-1, 0), (0, -1), (0, 1), (1, 0))
# An ant's step by heading (D-041): 0 up, 1 right, 2 down, 3 left.
_ANT_DX = (0, 1, 0, -1)
_ANT_DY = (-1, 0, 1, 0)

Ant = tuple[int, int, int]


class Engine:
    __slots__ = (
        "history",
        "_rule",
        "_table",
        "_flat",
        "_padded",
        "_neighbor_views",
        "_center",
        "_counts",
        "_index",
        "_wide_index",
        "_next",
        "_next_board",
        "_changed",
        "_age_index",
        "_age_previous",
        "_age_tables",
        "_kernel",
        "_mask",
        "_succ",
        "_hits",
        "_mask_flags",
        "_hit_flags",
        "_states",
        "_threshold",
        "_ant_turns",
        "_ant_next",
        "_row_step",
        "_row_pad",
        "_row_middle",
        "_row_views",
        "_row_index",
        "_row_wide",
        "_height",
        "_width",
    )

    def __init__(
        self,
        rule,
        board: np.ndarray,
        history_capacity: int = DEFAULT_CAPACITY,
        ants: Sequence[Ant] = (),
    ) -> None:
        """``rule`` is a ``rules`` rule: ``LifeRule``, ``BrainRule``, ``CyclicRule``,
        ``WireRule``, ``AntRule``, or ``ElementaryRule``; ``ants`` are Langton's ants
        as (x, y, heading)."""
        height, width = board.shape
        self._height = height
        self._width = width
        self.history = HistoryRing(height, width, history_capacity)
        self.history.reset(board)
        self._rule = rule
        self._table = rule.table()
        automaton = rule.automaton
        if automaton == LANGTONS_ANT:
            self._ant_turns = rule.turn_steps()
            self._ant_next = tuple(int(value) for value in self._table)
            self.history.set_ants(_checked_ants(ants, height, width))
        elif ants:
            raise ValueError("only Langton's Ant has ants")
        else:
            self._ant_turns = None
            self._ant_next = ()
        # The elementary rules' row buffers (D-047): the newest row with a wrapped
        # cell at each end, its left, middle, and right views, and the table index.
        # Allocated only for an elementary run (M9 review).
        self._row_step = automaton == ELEMENTARY
        if self._row_step:
            self._row_pad = np.zeros(width + 2, dtype=np.uint8)
            self._row_middle = self._row_pad[1 : width + 1]
            self._row_views = (self._row_pad[:width], self._row_middle, self._row_pad[2:])
            self._row_index = np.zeros(width, dtype=np.uint8)
            self._row_wide = np.zeros(width, dtype=np.intp)
        else:
            self._row_pad = self._row_middle = self._row_index = self._row_wide = None
            self._row_views = ()

        row = width + 2
        cells = height * row
        first = row + 1  # flat position of board cell (0, 0) in the padded buffer
        # Two spare cells let the last row's lower-right neighbor slice stay in bounds.
        flat = np.zeros((height + 2) * row + 2, dtype=np.uint8)
        self._flat = flat
        self._padded = flat[: (height + 2) * row].reshape(height + 2, row)
        neighbors = _VON_NEUMANN if getattr(rule, "neighborhood", "moore") == "von-neumann" else _MOORE
        offsets = tuple(dy * row + dx for dy, dx in neighbors)
        # Brian's Brain counts firing cells and Wireworld electron heads (state 1):
        # a 0/1 mask of the whole padded buffer.
        counts_heads = automaton in (BRIANS_BRAIN, WIREWORLD)
        counted = np.zeros_like(flat) if counts_heads else flat
        self._mask = counted
        self._neighbor_views = tuple(counted[first + o : first + o + cells] for o in offsets)
        self._center = flat[first : first + cells]
        self._counts = np.zeros(cells, dtype=np.uint8)
        self._index = np.zeros(cells, dtype=np.uint8)
        self._wide_index = np.zeros(cells, dtype=np.intp)
        self._next = np.zeros(cells, dtype=np.uint8)
        self._next_board = self._next.reshape(height, row)[:, :width]
        self._changed = np.zeros((height, width), dtype=bool)
        self._age_index = np.zeros((height, width), dtype=np.intp)
        self._age_previous = np.zeros((height, width), dtype=np.intp)
        self._succ = np.zeros(cells, dtype=np.uint8)
        self._hits = np.zeros(cells, dtype=np.uint8)
        # uint8 buffers viewed as bool take a comparison's 0/1 bytes in place.
        self._mask_flags = counted.view(np.bool_)
        self._hit_flags = self._hits.view(np.bool_)
        self._states = np.uint8(rule.states)
        self._threshold = np.uint8(getattr(rule, "threshold", 1))
        if automaton == CYCLIC:
            self._kernel = self._cyclic_index
            self._age_tables = None
        elif automaton == BRIANS_BRAIN:
            self._kernel = self._head_index
            self._age_tables = (_BRAIN_AGE_STEP, _BRAIN_AGE_EDIT)
        elif automaton == WIREWORLD:
            self._kernel = self._head_index
            self._age_tables = None
        elif automaton in (LANGTONS_ANT, ELEMENTARY):
            self._kernel = None
            self._age_tables = None
        else:
            self._kernel = self._life_index
            self._age_tables = (_AGE_STEP, _AGE_EDIT)
        # The starting board's ages: an edit from an empty board (all newborn).
        start_ages = self.history.current_ages
        if self._age_tables is None:
            start_ages.fill(0)
        else:
            np.copyto(start_ages, self._age_tables[1][board.astype(np.intp) << 8])

    @property
    def rule(self):
        return self._rule

    @property
    def states(self) -> int:
        return int(self._states)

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

    @property
    def ants(self) -> list[Ant]:
        """The current entry's ants as (x, y, heading); empty for other automata."""
        count = self.history.current_ant_count
        return [tuple(row) for row in self.history.current_ants[:count].tolist()]

    def step(self) -> bool:
        """Advance one generation; True when it equals the one before (still board).

        After a step back, the stored next generation is replayed instead of
        recomputed.
        """
        if self.history.forward():
            return self._is_still()
        if self._ant_turns is not None:
            return self._ant_step()
        if self._row_step:
            return self._elementary_step()

        source = self.history.current
        source_ages = self.history.current_ages
        padded = self._padded
        padded[1:-1, 1:-1] = source
        padded[0, 1:-1] = source[-1]
        padded[-1, 1:-1] = source[0]
        padded[:, 0] = padded[:, -2]
        padded[:, -1] = padded[:, 1]

        self._kernel()
        np.copyto(self._wide_index, self._index)
        # mode="clip" lets take write into ``out`` without a buffered copy.
        np.take(self._table, self._wide_index, out=self._next, mode="clip")

        target = self.history.push_slot()
        np.copyto(target, self._next_board)
        if self._age_tables is not None:
            self._age(self._age_tables[0], target, source_ages)
        return self._unchanged(target, source)

    def _ant_step(self) -> bool:
        """Move every ant once, in order (D-041); True when nothing changed."""
        history = self.history
        source = history.current
        source_ants = history.current_ants
        count = history.current_ant_count
        target = history.push_slot()
        np.copyto(target, source)
        ants = history.current_ants
        np.copyto(ants, source_ants)
        history.current_ant_count = count
        turns = self._ant_turns
        colors = self._ant_next
        width = self._width
        height = self._height
        moved = False
        for index in range(count):
            x = ants.item(index, 0)
            y = ants.item(index, 1)
            heading = ants.item(index, 2)
            color = target.item(y, x)
            turned = (heading + turns[color]) & 3
            target[y, x] = colors[color]
            nx = (x + _ANT_DX[turned]) % width
            ny = (y + _ANT_DY[turned]) % height
            ants[index, 0] = nx
            ants[index, 1] = ny
            ants[index, 2] = turned
            if nx != x or ny != y or turned != heading:
                moved = True
        return not moved and self._unchanged(target, source)

    def _elementary_step(self) -> bool:
        """Scroll up one row and compute the newest (D-047); True when nothing changed."""
        history = self.history
        source = history.current
        target = history.push_slot()
        np.copyto(target[:-1], source[1:])
        newest = source[-1]
        pad = self._row_pad
        np.copyto(self._row_middle, newest)
        width = self._width
        pad[0] = newest.item(width - 1)
        pad[width + 1] = newest.item(0)
        left, middle, right = self._row_views
        index = self._row_index
        np.multiply(left, _FOUR, out=index)
        np.add(index, middle, out=index)
        np.add(index, middle, out=index)
        np.add(index, right, out=index)
        np.copyto(self._row_wide, index)
        np.take(self._table, self._row_wide, out=target[-1], mode="clip")
        return self._unchanged(target, source)

    def _count(self) -> None:
        counts = self._counts
        views = self._neighbor_views
        np.add(views[0], views[1], out=counts)
        for view in views[2:]:
            np.add(counts, view, out=counts)

    def _life_index(self) -> None:
        """``state * 9 + live neighbors``."""
        self._count()
        np.multiply(self._center, _NINE, out=self._index)
        np.add(self._index, self._counts, out=self._index)

    def _head_index(self) -> None:
        """``state * 9 + state-1 neighbors`` (firing cells, electron heads), counted
        on the mask."""
        np.equal(self._flat, _ONE, out=self._mask_flags)
        self._count()
        np.multiply(self._center, _NINE, out=self._index)
        np.add(self._index, self._counts, out=self._index)

    def _cyclic_index(self) -> None:
        """``state * 2 + advances``: advances when enough neighbors hold the next state."""
        succ = self._succ
        hits = self._hits
        hit_flags = self._hit_flags
        counts = self._counts
        # The successor state, wrapping colors - 1 to 0.
        np.add(self._center, _ONE, out=succ)
        np.not_equal(succ, self._states, out=hit_flags)
        np.multiply(succ, hits, out=succ)
        views = self._neighbor_views
        np.equal(views[0], succ, out=hit_flags)
        np.copyto(counts, hits)
        for view in views[1:]:
            np.equal(view, succ, out=hit_flags)
            np.add(counts, hits, out=counts)
        np.greater_equal(counts, self._threshold, out=hit_flags)
        np.multiply(self._center, _TWO, out=self._index)
        np.add(self._index, hits, out=self._index)

    def step_back(self) -> bool:
        """Show the previous entry; False at the oldest kept one."""
        return self.history.back()

    def edit(self, board: np.ndarray, ants: Sequence[Ant] | None = None) -> bool:
        """Make ``board`` the present as an edited entry (D-006, D-023).

        The entries after the current one are dropped; the new entry keeps the
        current generation number. ``ants`` replace Langton's ants; None keeps
        them (D-042). An unchanged board and ants add nothing: False.
        """
        history = self.history
        if ants is not None:
            if self._ant_turns is None and ants:
                raise ValueError("only Langton's Ant has ants")
            ants = _checked_ants(ants, self._height, self._width)
        if self._row_step and not np.array_equal(board[:-1], history.current[:-1]):
            # D-008, D-049: the older rows are the run's history.
            raise ValueError("only the newest (bottom) row of an elementary run can be edited")
        kept = self.ants
        if self._unchanged(board, history.current) and (ants is None or ants == kept):
            return False
        generation = history.current_generation
        source_ages = history.current_ages
        target = history.push_slot(generation, edited=True)
        history.set_ants(kept if ants is None else ants)
        np.copyto(target, board)
        if self._age_tables is not None:
            self._age(self._age_tables[1], target, source_ages)
        else:
            self.history.current_ages.fill(0)
        return True

    def restart(self, board: np.ndarray, ants: Sequence[Ant] = ()) -> None:
        """Make a fresh start the next generation (a random run's reseed after a
        loop or an empty board). Unlike an edit it replaces the whole board, 1-D
        history included, and starts every age anew; the run before it stays in
        history for step back."""
        if ants and self._ant_turns is None:
            raise ValueError("only Langton's Ant has ants")
        checked = _checked_ants(ants, self._height, self._width) if ants else []
        target = self.history.push_slot()
        self.history.set_ants(checked)
        np.copyto(target, board)
        if self._age_tables is not None:
            self._age(self._age_tables[1], target, np.zeros_like(target))
        else:
            self.history.current_ages.fill(0)

    @property
    def ages(self) -> np.ndarray:
        """The current entry's age bytes, a view into history; don't modify it."""
        return self.history.current_ages

    def _age(self, table: np.ndarray, board: np.ndarray, previous: np.ndarray) -> None:
        """Write the newest entry's ages from ``previous`` and its ``board``."""
        index = self._age_index
        np.copyto(index, board)
        np.left_shift(index, _EIGHT_BITS, out=index)
        np.copyto(self._age_previous, previous)
        np.add(index, self._age_previous, out=index)
        np.take(table, index, out=self.history.current_ages, mode="clip")

    def _is_still(self) -> bool:
        history = self.history
        previous = history.previous
        if previous is None:
            return False
        if not self._unchanged(history.current, previous):
            return False
        before, count = history.previous_ants
        if count != history.current_ant_count:
            return False
        ants = history.current_ants
        return all(ants.item(i, j) == before.item(i, j) for i in range(count) for j in range(3))

    def _unchanged(self, board: np.ndarray, other: np.ndarray) -> bool:
        # count_nonzero, not .any(): the reduction behind .any() allocates ~5 KB.
        np.not_equal(board, other, out=self._changed)
        return np.count_nonzero(self._changed) == 0


def _checked_ants(ants: Sequence[Ant], height: int, width: int) -> list[Ant]:
    """``ants`` as (x, y, heading) tuples; ``ValueError`` for one off the board or
    more than ``MAX_ANTS``."""
    if len(ants) > MAX_ANTS:
        raise ValueError(f"at most {MAX_ANTS} ants")
    checked = []
    for ant in ants:
        x, y, heading = (int(value) for value in ant)
        if not (0 <= x < width and 0 <= y < height and 0 <= heading < 4):
            raise ValueError(f"ant {ant!r} is off the {width}x{height} board or has no heading 0-3")
        checked.append((x, y, heading))
    return checked
