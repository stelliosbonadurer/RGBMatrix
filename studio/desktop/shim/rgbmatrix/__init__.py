"""``rgbmatrix`` for a computer: the panel programs import this and draw on the screen.

The desktop app puts this folder on a program's ``PYTHONPATH`` and names a local port in
``EVOLVI_SCREEN``. A swapped canvas goes there; the swap waits for the next refresh, as
the panel's does.
"""

from __future__ import annotations

import os
import socket
import struct
import time
from typing import Any

from studio.engine.canvas import PictureCanvas

FrameCanvas = PictureCanvas


class RGBMatrixOptions:
    """Any option may be set; only the size means something on a screen."""

    rows = 32
    cols = 32
    chain_length = 1
    parallel = 1
    brightness = 100


class RGBMatrix(PictureCanvas):
    def __init__(self, options: Any = None) -> None:
        options = options or RGBMatrixOptions()
        size = os.environ.get("EVOLVI_SCREEN_SIZE")
        if size:
            width, height = (int(each) for each in size.split("x"))
        else:
            width, height = options.cols * options.chain_length, options.rows * options.parallel
        super().__init__(width, height)
        self.brightness = options.brightness
        self._period = 1.0 / float(os.environ.get("EVOLVI_SCREEN_HZ", "60"))
        self._next = time.perf_counter()
        self._front = PictureCanvas(width, height)
        host, port, token = os.environ["EVOLVI_SCREEN"].rsplit(":", 2)
        self._socket = socket.create_connection((host, int(port)), timeout=5)
        self._socket.sendall(token.encode())

    def CreateFrameCanvas(self) -> PictureCanvas:  # noqa: N802
        return PictureCanvas(self.width, self.height)

    def SwapOnVSync(self, canvas: PictureCanvas, framerate_fraction: int = 1) -> PictureCanvas:  # noqa: N802
        self._socket.sendall(struct.pack("<HH", canvas.width, canvas.height) + canvas.rgba.tobytes())
        period = self._period * max(1, framerate_fraction)
        now = time.perf_counter()
        self._next = max(self._next + period, now)
        time.sleep(max(0.0, self._next - now))
        self._front, shown = canvas, self._front
        return shown


from . import graphics  # noqa: E402

__all__ = ["FrameCanvas", "RGBMatrix", "RGBMatrixOptions", "graphics"]
