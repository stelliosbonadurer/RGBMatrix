"""Puts a layer's own picture on the panel, for layer types that draw one.

Named allocations, each time a picture is taken: its Pillow image, or the list of its lit
pixels when other layers show below this one.
"""

from __future__ import annotations

from typing import Any

import numpy as np  # type: ignore

try:
    from PIL import Image
except ModuleNotFoundError:  # the browser demo has none
    Image = None  # type: ignore[assignment]


class PicturePainter:
    """Keeps the last picture, so frames without a new one only draw it again."""

    __slots__ = ("_at_bottom", "_image", "pixels")

    def __init__(self, at_bottom: bool) -> None:
        self._at_bottom = at_bottom and Image is not None
        self._image: Any = None
        self.pixels: list[tuple[int, int, int, int, int]] = []

    def take(self, picture: np.ndarray) -> None:
        """A (height, width, 3) picture of bytes, which may change afterwards."""
        if self._at_bottom:
            self._image = Image.fromarray(picture, "RGB")
            return
        # Only the lit ones, so the layers below show around them.
        rows, columns = np.nonzero(picture.any(axis=2))
        self.pixels = np.column_stack((columns, rows, picture[rows, columns])).tolist()

    def draw(self, canvas: Any) -> None:
        if self._image is not None:
            canvas.SetImage(self._image, 0, 0)
            return
        set_pixel = canvas.SetPixel
        for pixel in self.pixels:
            set_pixel(*pixel)


__all__ = ["PicturePainter"]
