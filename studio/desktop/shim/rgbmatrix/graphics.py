"""``rgbmatrix.graphics``: colors, lines, circles, and BDF fonts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from studio.engine.canvas import packed

FONTS = Path(__file__).resolve().parents[2] / "fonts"


class Color:
    def __init__(self, red: int = 0, green: int = 0, blue: int = 0) -> None:
        self.red, self.green, self.blue = red, green, blue


class Font:
    """A BDF font. Without the driver's checkout, the Studio's own copies are read."""

    def __init__(self) -> None:
        self.height = self.baseline = 0
        # code -> advance, width, height, left, bottom, rows of bits
        self._glyphs: dict[int, tuple[int, int, int, int, int, list[int]]] = {}

    def LoadFont(self, path: str) -> None:  # noqa: N802
        source = Path(path)
        if not source.is_file():
            source = FONTS / source.name
        code = advance = 0
        box = (0, 0, 0, 0)
        rows: list[int] | None = None
        for line in source.read_text(encoding="latin-1").splitlines():
            word, _, rest = line.partition(" ")
            if rows is not None:
                if word == "ENDCHAR":
                    self._glyphs[code] = (advance, *box, rows)
                    rows = None
                else:
                    # Left-aligned to whole bytes; keep only the glyph's own columns.
                    rows.append(int(word, 16) >> (len(word) * 4 - box[0]))
            elif word == "FONTBOUNDINGBOX":
                _width, height, _x, y = map(int, rest.split())
                self.height, self.baseline = height, height + y
            elif word == "ENCODING":
                code = int(rest.split()[0])
            elif word == "DWIDTH":
                advance = int(rest.split()[0])
            elif word == "BBX":
                box = tuple(map(int, rest.split()))  # type: ignore[assignment]
            elif word == "BITMAP":
                rows = []

    def CharacterWidth(self, character: int) -> int:  # noqa: N802
        glyph = self._glyphs.get(character)
        return -1 if glyph is None else glyph[0]

    def draw(self, canvas: Any, x: int, y: int, color: Color, character: int) -> int:
        """Draw one character with its baseline at ``y``; returns how far to move on."""
        glyph = self._glyphs.get(character) or self._glyphs.get(0xFFFD)
        if glyph is None:
            return 0
        advance, width, height, left, bottom, rows = glyph
        top = y - height - bottom
        for row, bits in enumerate(rows):
            for column in range(width):
                if bits >> (width - 1 - column) & 1:
                    canvas.SetPixel(x + left + column, top + row, color.red, color.green, color.blue)
        return advance


def DrawText(canvas: Any, font: Font, x: int, y: int, color: Color, text: str) -> int:  # noqa: N802
    start = x
    for character in text:
        x += font.draw(canvas, x, y, color, ord(character))
    return x - start


def DrawLine(canvas: Any, x0: int, y0: int, x1: int, y1: int, color: Color) -> None:  # noqa: N802
    canvas.line(x0, y0, x1, y1, packed(color.red, color.green, color.blue))


def DrawCircle(canvas: Any, x: int, y: int, radius: int, color: Color) -> None:  # noqa: N802
    across, down, error = radius, 0, 1 - radius
    while across >= down:
        for dx, dy in ((across, down), (down, across)):
            for sx in (-1, 1):
                for sy in (-1, 1):
                    canvas.SetPixel(x + sx * dx, y + sy * dy, color.red, color.green, color.blue)
        down += 1
        if error < 0:
            error += 2 * down + 1
        else:
            across -= 1
            error += 2 * (down - across) + 1
