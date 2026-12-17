"""The board as text for the runtime relay (cellular-automata D-022).

The relay forwards strings of at most 256 characters and lists of at most 32 items
(``web_service._bounded_runtime_value``). A board goes row by row, one hex digit
per cell (states 0-15), cut into strings of 128 digits: two rows each on the 64x64
panel, 32 strings in all. ``static/js/programs/ca_board.js`` holds the page's copy.

Langton's ants (D-042) go beside the rows as ``ants``: a list of at most
``MAX_ANTS`` ``[x, y, heading]`` lists (heading 0 up, 1 right, 2 down, 3 left).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .rule_notation import MAX_ANTS

CHUNK_DIGITS = 128
MAX_CHUNKS = 32
MAX_CELLS = CHUNK_DIGITS * MAX_CHUNKS
_HEX = "0123456789abcdef"
_DIGIT_VALUES = {char: index for index, char in enumerate(_HEX)}


def can_encode(height: int, width: int) -> bool:
    return height * width <= MAX_CELLS


def encode_frame(board: np.ndarray) -> dict[str, Any]:
    height, width = board.shape
    if not can_encode(height, width):
        raise ValueError(f"a {width}x{height} board is too large to edit (at most {MAX_CELLS} cells)")
    digits = "".join(_HEX[int(value)] for value in board.reshape(-1).tolist())
    rows = [digits[start : start + CHUNK_DIGITS] for start in range(0, len(digits), CHUNK_DIGITS)]
    return {"width": int(width), "height": int(height), "rows": rows}


def decode_frame(payload: Any, height: int, width: int, states: int) -> np.ndarray:
    """A new ``(height, width)`` board from ``{"rows": [...]}``; ``ValueError`` if bad."""
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, str) for row in rows):
        raise ValueError("frame rows must be a list of strings")
    cells = height * width
    expected = -(-cells // CHUNK_DIGITS)
    if len(rows) != expected or any(len(row) != CHUNK_DIGITS for row in rows[:-1]):
        raise ValueError(f"a {width}x{height} frame is {expected} strings of {CHUNK_DIGITS} digits")
    digits = "".join(rows)
    if len(digits) != cells:
        raise ValueError(f"a {width}x{height} frame has {cells} cells, not {len(digits)}")
    try:
        values = [_DIGIT_VALUES[char] for char in digits]
    except KeyError as exc:
        raise ValueError(f"frame cell {exc.args[0]!r} is not a hex digit") from None
    if max(values, default=0) >= states:
        raise ValueError(f"frame uses state {max(values)}; this automaton has 0-{states - 1}")
    return np.array(values, dtype=np.uint8).reshape(height, width)


def encode_ants(ants) -> list[list[int]]:
    return [[int(x), int(y), int(heading)] for x, y, heading in ants]


def decode_ants(value: Any, height: int, width: int) -> list[tuple[int, int, int]]:
    """Ants from a frame's ``ants`` list; ``ValueError`` if bad (D-042)."""
    if not isinstance(value, list) or len(value) > MAX_ANTS:
        raise ValueError(f"ants must be a list of at most {MAX_ANTS} [x, y, heading] items")
    ants = []
    for ant in value:
        if not (isinstance(ant, list) and len(ant) == 3 and all(type(item) is int for item in ant)):
            raise ValueError("each ant must be [x, y, heading] whole numbers")
        x, y, heading = ant
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"ant at ({x}, {y}) is off the {width}x{height} board")
        if not 0 <= heading < 4:
            raise ValueError(f"ant heading {heading} is not 0-3 (up, right, down, left)")
        ants.append((x, y, heading))
    return ants
