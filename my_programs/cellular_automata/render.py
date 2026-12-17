"""Draw a board onto a canvas: the background, then one ``SetPixel`` per lit cell.

D-011, extended by M5 (D-027, D-028): a black background is ``Clear()``, any other
is ``Fill``; then each cell whose value has a color in ``table`` is set. The values
are the board (plain mode: state 1 is alive) or the age bytes (age mode, which also
lights trails). The canvas is passed in, so this module needs no ``rgbmatrix``. Its
cost grows with the number of lit cells; the perf measurement times the dense case.
"""

from __future__ import annotations

from typing import Protocol, Sequence

import numpy as np

from .palettes import BUILTIN, Color, parse_hex

BLACK: Color = (0, 0, 0)
# The built-in Life palettes' alive colors (D-016 names); launch choices are
# pinned to ``palettes.BUILTIN`` plus ``custom``.
PALETTES: dict[str, Color] = {name: parse_hex(colors["alive"]) for name, colors in BUILTIN["life"].items()}
LIVE_COLOR: Color = PALETTES["white"]


class Canvas(Protocol):
    def Clear(self) -> None: ...

    def Fill(self, red: int, green: int, blue: int) -> None: ...

    def SetPixel(self, x: int, y: int, red: int, green: int, blue: int) -> None: ...


def plain_table(alive: Color) -> list[Color | None]:
    """A board's table: state 1 is ``alive``; nothing else is drawn."""
    return [None, alive]


def draw_cells(
    canvas: Canvas,
    values: np.ndarray,
    table: Sequence[Color | None],
    background: Color = BLACK,
) -> int:
    """Draw and return how many cells were lit.

    Per call it allocates the nonzero row and column index arrays, the values at
    them, and their Python lists: the named per-frame allocations.
    """
    if background == BLACK:
        canvas.Clear()
    else:
        canvas.Fill(*background)
    rows, cols = np.nonzero(values)
    set_pixel = canvas.SetPixel
    limit = len(table)
    lit = 0
    for y, x, value in zip(rows.tolist(), cols.tolist(), values[rows, cols].tolist()):
        color = table[value] if value < limit else None
        if color is not None:
            set_pixel(x, y, *color)
            lit += 1
    return lit


def draw_ants(canvas: Canvas, ants: Sequence[tuple[int, int, int]], color: Color) -> int:
    """Draw each Langton's ant over its cell (D-045); returns how many."""
    for x, y, _heading in ants:
        canvas.SetPixel(x, y, *color)
    return len(ants)


def draw_live_cells(canvas: Canvas, board: np.ndarray, color: Color = LIVE_COLOR) -> int:
    """The M1 drawing: ``color`` cells on black."""
    return draw_cells(canvas, board, plain_table(color))
