"""Parse RLE pattern text (the format of the jslife ``.lif`` files) into a board.

Fixes the legacy decoder (``legacy_scripts/gameoflife.py``): a run count before ``$``
skips that many rows, the ``rule =`` header is returned, ``!`` ends the pattern, and
a live cell outside the declared ``x``/``y`` is an error rather than silently kept.
The scan itself is ``rle_text`` (NumPy-free, shared with the controller's check).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rle_text import parse_header, scan_rle

__all__ = ["Pattern", "parse_header", "parse_rle"]


@dataclass(frozen=True)
class Pattern:
    """Cells as a ``(height, width)`` uint8 array of states, the header's rule, and
    Langton's ants as (x, y, heading) in pattern coordinates (D-044)."""

    cells: np.ndarray
    rule: str | None
    ants: tuple[tuple[int, int, int], ...] = ()

    @property
    def width(self) -> int:
        return int(self.cells.shape[1])

    @property
    def height(self) -> int:
        return int(self.cells.shape[0])


def parse_rle(text: str, source: str = "<rle>", max_state: int = 1) -> Pattern:
    """The pattern as a board; a state above ``max_state`` is an error.

    Life-like rules have two states, so ``max_state`` defaults to 1: the engine's
    lookup table has no row for a third state.
    """
    scanned = scan_rle(text, source)
    if scanned.max_state > max_state:
        raise ValueError(
            f"{source}: state {scanned.max_state} is not used by this automaton "
            f"(states 0-{max_state})"
        )
    cells = np.zeros((scanned.height, scanned.width), dtype=np.uint8)
    for row, column, count, state in scanned.runs:
        cells[row, column : column + count] = state
    return Pattern(cells=cells, rule=scanned.rule, ants=scanned.ants)
