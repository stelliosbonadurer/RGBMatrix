"""Draw a board onto a canvas: clear, then one ``SetPixel`` per live cell (D-011).

The canvas is passed in, so this module needs no ``rgbmatrix``. Its cost grows with
the number of live cells; the perf measurement times the dense case.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np

LIVE_COLOR = (255, 255, 255)


class Canvas(Protocol):
    def Clear(self) -> None: ...

    def SetPixel(self, x: int, y: int, red: int, green: int, blue: int) -> None: ...


def draw_live_cells(
    canvas: Canvas, board: np.ndarray, color: tuple[int, int, int] = LIVE_COLOR
) -> int:
    """Draw ``board`` and return how many cells were lit.

    Per call it allocates the live-cell row and column index arrays
    (``np.nonzero``) and their two Python lists: the named per-frame allocations.
    """
    canvas.Clear()
    rows, cols = np.nonzero(board)
    red, green, blue = color
    set_pixel = canvas.SetPixel
    for y, x in zip(rows.tolist(), cols.tolist()):
        set_pixel(x, y, red, green, blue)
    return len(rows)
