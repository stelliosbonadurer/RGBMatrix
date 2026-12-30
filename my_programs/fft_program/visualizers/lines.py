"""Native one-color lines, for the canvas that has them.

One ``graphics.DrawLine`` call sets a whole run of pixels in C++, where ``SetPixel``
costs a Python call for each. Only the panel's own canvas can take one, so there are
none until ``core.matrix_app``, the one importer of the panel library, hands it over.
"""
from typing import Any, Callable, Optional

_canvas_type: Any = None
_graphics: Any = None

# ``line(canvas, x0, y0, x1, y1, (r, g, b))``, both ends included.
LineDrawer = Callable[[Any, int, int, int, int, tuple], None]


def use_native_lines(canvas_type: Any, graphics: Any) -> None:
    """Draw lines on ``canvas_type`` with the panel library's ``graphics`` module."""
    global _canvas_type, _graphics
    _canvas_type, _graphics = canvas_type, graphics


def _native_line(canvas: Any, x0: int, y0: int, x1: int, y1: int, color: tuple) -> None:
    _graphics.DrawLine(canvas, x0, y0, x1, y1, _graphics.Color(*color))


def line_drawer(canvas: Any) -> Optional[LineDrawer]:
    """How to draw a line on ``canvas``, or None if it takes only single pixels."""
    if _canvas_type is not None and isinstance(canvas, _canvas_type):
        return _native_line
    return None
