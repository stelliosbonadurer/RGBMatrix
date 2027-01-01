"""The panel canvas as one RGBA picture in memory, for any size.

It takes the calls the programs make on the native canvas. ``SetPixel`` is the hot one
(a Python call for each pixel), so it is one write into a 32-bit view of the picture.
"""

from __future__ import annotations

import sys
from typing import Any

import numpy as np

_SHIFTS = (0, 8, 16, 24) if sys.byteorder == "little" else (24, 16, 8, 0)
_R, _G, _B, _A = _SHIFTS
_OPAQUE = 255 << _A


def packed(r: Any, g: Any, b: Any) -> int:
    """One pixel as the picture stores it; each part wraps to a byte like the driver's."""
    return (int(r) & 255) << _R | (int(g) & 255) << _G | (int(b) & 255) << _B | _OPAQUE


class PictureCanvas:
    """``width`` x ``height`` RGBA bytes with the native canvas's drawing calls."""

    def __init__(self, width: int, height: int) -> None:
        self.width = int(width)
        self.height = int(height)
        self._data = bytearray(self.width * self.height * 4)
        self._cells = memoryview(self._data).cast("I")
        self._grid = np.frombuffer(self._data, dtype=np.uint32).reshape(self.height, self.width)
        self.rgba = np.frombuffer(self._data, dtype=np.uint8).reshape(self.height, self.width, 4)
        self.Clear()

    @property
    def pixels(self) -> np.ndarray:
        """The picture as ``(height, width, 3)``, a view."""
        return self.rgba[:, :, :3]

    def SetPixel(self, x: int, y: int, r: int, g: int, b: int) -> None:  # noqa: N802
        if 0 <= x < self.width and 0 <= y < self.height:
            self._cells[int(y) * self.width + int(x)] = packed(r, g, b)

    def Clear(self) -> None:  # noqa: N802
        self._grid.fill(_OPAQUE)

    def Fill(self, r: int, g: int, b: int) -> None:  # noqa: N802
        self._grid.fill(packed(r, g, b))

    def SetImage(self, image: Any, offset_x: int = 0, offset_y: int = 0, unsafe: bool = True) -> None:  # noqa: N802
        source = np.asarray(image.convert("RGB"))
        left, top = max(0, offset_x), max(0, offset_y)
        right = min(self.width, offset_x + source.shape[1])
        bottom = min(self.height, offset_y + source.shape[0])
        if right > left and bottom > top:
            self.pixels[top:bottom, left:right] = source[
                top - offset_y : bottom - offset_y, left - offset_x : right - offset_x
            ]

    def line(self, x0: int, y0: int, x1: int, y1: int, color: int) -> None:
        """A line in a :func:`packed` color, both ends included."""
        if x0 == x1 or y0 == y1:
            left, right = sorted((int(x0), int(x1)))
            top, bottom = sorted((int(y0), int(y1)))
            if right >= 0 and bottom >= 0:
                self._grid[max(0, top) : bottom + 1, max(0, left) : right + 1] = color
            return
        steps = max(abs(x1 - x0), abs(y1 - y0))
        for step in range(steps + 1):
            x = round(x0 + (x1 - x0) * step / steps)
            y = round(y0 + (y1 - y0) * step / steps)
            if 0 <= x < self.width and 0 <= y < self.height:
                self._cells[y * self.width + x] = color


class LineGraphics:
    """The two ``rgbmatrix.graphics`` names the bars' native lines use."""

    @staticmethod
    def Color(r: int, g: int, b: int) -> int:  # noqa: N802
        return packed(r, g, b)

    @staticmethod
    def DrawLine(canvas: PictureCanvas, x0: int, y0: int, x1: int, y1: int, color: int) -> None:  # noqa: N802
        canvas.line(x0, y0, x1, y1, color)


def install_canvas(runtime: Any) -> PictureCanvas:
    """Give a ``BrowserFftRuntime`` this canvas, and its bars the fast lines."""

    canvas = PictureCanvas(runtime.width, runtime.height)
    runtime.canvas = canvas
    try:
        from visualizers.lines import use_native_lines
    except ImportError:  # an older version of the code draws every pixel itself
        return canvas
    use_native_lines(PictureCanvas, LineGraphics)
    return canvas
