"""Parse RLE pattern text (the format of the jslife ``.lif`` files).

Fixes the legacy decoder (``legacy_scripts/gameoflife.py``): a run count before ``$``
skips that many rows, the ``rule =`` header is returned, ``!`` ends the pattern, and
a live cell outside the declared ``x``/``y`` is an error rather than silently kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

_HEADER = re.compile(
    r"^\s*x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)\s*(?:,\s*rule\s*=\s*(\S+))?\s*$",
    re.IGNORECASE,
)
_DEAD = frozenset("b.")
_ALIVE = frozenset("oA")


@dataclass(frozen=True)
class Pattern:
    """Cells as a ``(height, width)`` uint8 array of 0 and 1, and the header's rule."""

    cells: np.ndarray
    rule: str | None

    @property
    def width(self) -> int:
        return int(self.cells.shape[1])

    @property
    def height(self) -> int:
        return int(self.cells.shape[0])


def parse_header(line: str) -> tuple[int, int, str | None] | None:
    """``(x, y, rule)`` from an ``x = .., y = ..`` line, or None for any other line."""
    match = _HEADER.match(line)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), match.group(3)


def parse_rle(text: str, source: str = "<rle>") -> Pattern:
    lines = text.splitlines()
    header = None
    body_start = 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        header = parse_header(stripped)
        if header is None:
            raise ValueError(f"{source}: expected an 'x = .., y = ..' header, got {stripped!r}")
        body_start = index + 1
        break
    if header is None:
        raise ValueError(f"{source}: no 'x = .., y = ..' header")
    width, height, rule = header
    cells = np.zeros((height, width), dtype=np.uint8)

    x = y = 0
    run = ""
    for line in lines[body_start:]:
        if line.lstrip().startswith("#"):
            continue
        for char in line:
            if char.isspace():
                continue
            if char.isdigit():
                run += char
                continue
            count = int(run) if run else 1
            run = ""
            if char == "!":
                return Pattern(cells=cells, rule=rule)
            if char == "$":
                y += count
                x = 0
            elif char in _DEAD:
                x += count
            elif char in _ALIVE:
                if y >= height or x + count > width:
                    raise ValueError(
                        f"{source}: live cell at row {y}, columns {x}-{x + count - 1} "
                        f"is outside the declared {width}x{height}"
                    )
                cells[y, x : x + count] = 1
                x += count
            else:
                raise ValueError(f"{source}: unexpected character {char!r} in pattern")
    return Pattern(cells=cells, rule=rule)
