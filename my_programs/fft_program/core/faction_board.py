"""A board of living cells that belong to factions: Conway's Game of Life or Brian's Brain.

All factions share one wrapping board and one rule. With ``falling`` its top and bottom are
open instead: what ``fall`` moves past the bottom is gone. What is different from the plain
rules:

- A new cell belongs to the faction of one of its parents, chosen by chance. So the side
  with more parents there usually gets it, and where two colors meet, they fight.
- Every cell carries the generations it has left. A spawn starts with all of them, each
  generation takes one, and a child gets what its parent has left. So without new spawns
  the whole board is empty a known time later, whatever the pattern. With ``forever`` no
  cell runs out: each starts with that many at its own birth, and stops at its last one.

The step works in buffers made once, as the Cellular Automata engine does: every array it
touches is one contiguous run over rows of ``width + 2`` cells, the board plus two spare
columns that stay off, so the neighbors are flat slices of one padded buffer. Named
allocations: for each generation the births and their eight neighbors (up to a few hundred
births), for each spawn its small patch, and for each fall a copy of the board.
"""

from __future__ import annotations

import numpy as np  # type: ignore

LIFE, BRAIN = "life", "brain"
RULES = (LIFE, BRAIN)
OFF, ALIVE, DYING = 0, 1, 2  # only Brian's Brain has dying cells
MAX_FACTIONS = 6
MAX_GENERATIONS = 60_000  # of a spawn; they are 16-bit numbers
SPAWN_DENSITY = 0.5  # of a patch, in the Game of Life

_TWO, _THREE = np.uint8(2), np.uint8(3)


class FactionBoard:
    """``state``, ``faction`` and ``left`` (generations) are (height, width) views."""

    def __init__(
        self,
        width: int,
        height: int,
        rule: str,
        rng: np.random.Generator | None = None,
        forever: int = 0,
        falling: bool = False,
    ) -> None:
        self.width, self.height, self.rule = width, height, rule
        self.forever, self.falling = forever, falling
        self.rng = rng if rng is not None else np.random.default_rng()
        row = width + 2
        cells = height * row
        first = row + 1  # flat position of cell (0, 0) in the padded buffer
        self._first = first
        self._state = np.zeros(cells, np.uint8)
        self._faction = np.zeros(cells, np.uint8)
        self._left = np.zeros(cells, np.uint16)
        self.state = self._state.reshape(height, row)[:, :width]
        self.faction = self._faction.reshape(height, row)[:, :width]
        self.left = self._left.reshape(height, row)[:, :width]
        # The living cells with a wrapped border; two spare cells keep the last slice in bounds.
        padded = np.zeros((height + 2) * row + 2, np.uint8)
        self._padded = padded[: (height + 2) * row].reshape(height + 2, row)
        self._living = padded[first:first + cells]
        self._living_flags = self._living.view(np.bool_)
        offsets = [dy * row + dx for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
        self._neighbors = tuple(padded[first + o:first + o + cells] for o in offsets)
        self._offsets = np.array(offsets, np.intp)[:, None] + first
        # Where the cell at each padded place really is, past the edges too.
        rows, columns = np.meshgrid(
            (np.arange(height + 2) - 1) % height, (np.arange(row) - 1) % width, indexing="ij")
        self._home = (rows * row + columns).ravel()
        if falling:  # nothing is there: a spare cell, which is always off
            self._home[:row] = self._home[-row:] = width
        self._count = np.zeros(cells, np.uint8)
        self._flags = np.zeros(cells, np.bool_)
        self._birth = np.zeros(cells, np.bool_)
        self._spare_births = self._birth.reshape(height, row)[:, width:]
        self._stay = np.zeros(cells, np.bool_)

    def step(self) -> None:
        """One generation."""
        state, left, living = self._state, self._left, self._living_flags
        birth, flags, count = self._birth, self._flags, self._count
        np.equal(state, ALIVE, out=living)
        padded = self._padded
        if self.falling:
            padded[0] = padded[-1] = OFF
        else:
            padded[0, 1:-1] = padded[-2, 1:-1]
            padded[-1, 1:-1] = padded[1, 1:-1]
        padded[:, 0] = padded[:, -2]
        padded[:, -1] = padded[:, 1]
        views = self._neighbors
        np.add(views[0], views[1], out=count)
        for view in views[2:]:
            np.add(count, view, out=count)
        life = self.rule == LIFE
        np.equal(count, _THREE if life else _TWO, out=birth)
        if life:
            np.equal(count, _TWO, out=self._stay)
            np.logical_or(self._stay, birth, out=self._stay)
        np.equal(state, OFF, out=flags)
        np.logical_and(birth, flags, out=birth)
        self._spare_births.fill(False)
        born = np.flatnonzero(birth)
        faction_of, left_of = self._parents(born)
        # The living stay, or start to die; the dying are gone.
        if life:
            np.logical_and(living, self._stay, out=self._stay)
            np.copyto(state, self._stay)
        else:
            np.multiply(self._living, _TWO, out=state)
        state[born] = ALIVE
        self._faction[born] = faction_of
        left[born] = self.forever or left_of
        # A generation has passed for all of them.
        if self.forever:
            np.greater(left, 1, out=flags)
            np.subtract(left, flags, out=left)
            return
        np.greater(left, 0, out=flags)
        np.subtract(left, flags, out=left)
        np.greater(left, 0, out=flags)
        np.multiply(state, flags, out=state)

    def _parents(self, born: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The faction and generations left of one living neighbor of each new cell."""
        around = self._home[self._offsets + born]
        # The highest draw among the living ones: each has the same chance.
        draw = self.rng.random(around.shape, np.float32)
        draw[self._state[around] != ALIVE] = -1.0
        chosen = around[draw.argmax(axis=0), np.arange(len(born))]
        return self._faction[chosen], self._left[chosen]

    def spawn(self, faction: int, x: float, y: float, size: float, generations: int) -> None:
        """A round patch of random cells around (x, y), in place of what was there."""
        reach = np.arange(-int(size / 2.0), int(size / 2.0) + 1)
        inside = np.add.outer(reach * reach, reach * reach) <= (size / 2.0) ** 2
        down, across = np.nonzero(inside)
        rows = down + reach[0] + int(y)
        if self.falling:
            on_board = (rows >= 0) & (rows < self.height)
            rows, across = rows[on_board], across[on_board]
        rows = rows % self.height
        columns = (across + reach[0] + int(x)) % self.width
        if self.rule == LIFE:
            self.state[rows, columns] = self.rng.random(len(rows)) < SPAWN_DENSITY
        else:
            self.state[rows, columns] = self.rng.integers(OFF, DYING + 1, len(rows))
        self.faction[rows, columns] = faction
        self.left[rows, columns] = generations

    def fall(self, rows: int) -> None:
        """All cells move down; the top is empty then, and the lowest ones are gone."""
        kept = max(0, self.height - rows)
        for cells in (self.state, self.faction, self.left):
            cells[self.height - kept:] = cells[:kept].copy()
            cells[:self.height - kept] = 0

    def rescale(self, before: int, after: int) -> None:
        """Another number of generations stands for the same time: ``after`` for ``before``."""
        left = self._left
        scaled = np.rint(left * (after / before))
        np.clip(scaled, 1, MAX_GENERATIONS, out=scaled)
        scaled[left == 0] = 0
        np.copyto(left, scaled, casting="unsafe")

    def adopt(self, previous: "FactionBoard", factions: int) -> None:
        """Keep the cells of the factions that are still there, on a board of the same size."""
        if (previous.width, previous.height) != (self.width, self.height):
            return
        np.copyto(self._state, previous._state)
        np.copyto(self._faction, previous._faction)
        np.copyto(self._left, previous._left)
        self._state[self._faction >= factions] = OFF
        if self.rule == LIFE:
            self._state[self._state == DYING] = OFF


__all__ = [
    "ALIVE", "BRAIN", "DYING", "FactionBoard", "LIFE", "MAX_FACTIONS", "MAX_GENERATIONS", "OFF",
    "RULES",
]
