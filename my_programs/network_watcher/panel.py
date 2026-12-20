"""Put ``render`` operations on the real panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import render

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_fonts() -> dict[str, Any]:
    """Load before matrix init: the driver then drops to an account that can't read home."""

    import rgbmatrix.graphics as graphics

    candidates = (
        PROJECT_ROOT / "rpi-rgb-led-matrix" / "fonts",
        Path.home() / "rpi-rgb-led-matrix" / "fonts",
    )
    directory = next((c for c in candidates if (c / "4x6.bdf").is_file()), candidates[0])
    fonts = {}
    for key, filename in ((render.SMALL, "4x6.bdf"), (render.MEDIUM, "5x8.bdf"), (render.BIG, "10x20.bdf")):
        font = graphics.Font()
        font.LoadFont(str(directory / filename))
        fonts[key] = font
    return fonts


def draw(canvas: Any, ops: list[render.Op], fonts: dict[str, Any], graphics: Any) -> None:
    canvas.Clear()
    paint(canvas, ops, fonts, graphics)


def paint(canvas: Any, ops: list[render.Op], fonts: dict[str, Any], graphics: Any) -> None:
    """Draw over what the canvas already shows."""

    for op in ops:
        if isinstance(op, render.Rect):
            for y in range(op.y0, op.y1 + 1):
                for x in range(op.x0, op.x1 + 1):
                    canvas.SetPixel(x, y, *op.color)
        else:
            graphics.DrawText(canvas, fonts[op.font], op.x, op.baseline, graphics.Color(*op.color), op.text)
