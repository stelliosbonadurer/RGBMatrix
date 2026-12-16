"""Read RLE pattern text without NumPy (cellular-automata M4, D-024).

The controller checks saved patterns with this before a save, and it must not
import NumPy (tests/test_import_boundaries.py); ``rle.parse_rle`` builds the board
array from the same scan.

States: ``b`` and ``.`` are dead (0); ``o`` is alive (1); ``A``-``X`` are states
1-24 (Golly's multi-state letters, used by Brian's Brain, Wireworld, and the
cyclic automaton). A run count before ``$`` skips that many rows, and ``!`` ends
the pattern. A live cell outside the declared ``x``/``y`` is an error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADER = re.compile(
    r"^\s*x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)\s*(?:,\s*rule\s*=\s*(\S+))?\s*$",
    re.IGNORECASE,
)
_DEAD = frozenset("b.")


def _state_of(char: str) -> int | None:
    if char in _DEAD:
        return 0
    if char == "o":
        return 1
    if "A" <= char <= "X":
        return ord(char) - ord("A") + 1
    return None


@dataclass(frozen=True)
class ScannedPattern:
    """The header and every run of non-dead cells as ``(row, column, count, state)``."""

    width: int
    height: int
    rule: str | None
    runs: tuple[tuple[int, int, int, int], ...]

    @property
    def max_state(self) -> int:
        return max((run[3] for run in self.runs), default=0)


def parse_header(line: str) -> tuple[int, int, str | None] | None:
    """``(x, y, rule)`` from an ``x = .., y = ..`` line, or None for any other line."""
    match = _HEADER.match(line)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), match.group(3)


def scan_rle(text: str, source: str = "<rle>") -> ScannedPattern:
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

    runs: list[tuple[int, int, int, int]] = []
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
                return ScannedPattern(width, height, rule, tuple(runs))
            if char == "$":
                y += count
                x = 0
                continue
            state = _state_of(char)
            if state is None:
                raise ValueError(f"{source}: unexpected character {char!r} in pattern")
            if state:
                if y >= height or x + count > width:
                    raise ValueError(
                        f"{source}: live cell at row {y}, columns {x}-{x + count - 1} "
                        f"is outside the declared {width}x{height}"
                    )
                runs.append((y, x, count, state))
            x += count
    return ScannedPattern(width, height, rule, tuple(runs))
