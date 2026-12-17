"""The pattern library: built-in classics plus the jslife ``.lif`` files that fit.

A file larger than the board is left out of the index, never cropped or wrapped
(D-002). The index reads only each file's header line.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .classics import CLASSICS
from .rle import Pattern, parse_header, parse_rle

JSLIFE_ROOT = Path(__file__).resolve().parents[2] / "gameoflife_patterns" / "jslife"


@dataclass(frozen=True)
class LibraryEntry:
    """``id`` is ``classic/<name>`` or the jslife path without ``.lif``."""

    id: str
    width: int
    height: int
    rule: str | None
    path: Path | None = None


def _header_of(text: str) -> tuple[int, int, str | None] | None:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return parse_header(stripped)
    return None


def build_index(
    root: Path = JSLIFE_ROOT, max_width: int = 64, max_height: int = 64
) -> list[LibraryEntry]:
    """Classics first, then jslife files by id; only patterns that fit the board."""
    entries = []
    for pattern_id, text in CLASSICS.items():
        header = _header_of(text)
        assert header is not None, pattern_id
        width, height, rule = header
        if width <= max_width and height <= max_height:
            entries.append(LibraryEntry(pattern_id, width, height, rule))
    for path in sorted(root.rglob("*.lif")):
        header = _header_of(path.read_text(encoding="utf-8", errors="replace"))
        if header is None:
            continue
        width, height, rule = header
        if width <= max_width and height <= max_height:
            pattern_id = path.relative_to(root).with_suffix("").as_posix()
            entries.append(LibraryEntry(pattern_id, width, height, rule, path))
    return entries


def load_pattern(pattern_id: str, root: Path = JSLIFE_ROOT) -> Pattern:
    text = CLASSICS.get(pattern_id)
    if text is not None:
        return parse_rle(text, pattern_id)
    path = (root / pattern_id).with_suffix(".lif")
    parts = Path(pattern_id).parts
    if not pattern_id or Path(pattern_id).is_absolute() or ".." in parts or not path.is_file():
        raise ValueError(f"unknown pattern {pattern_id!r}; see --list-patterns")
    return parse_rle(path.read_text(encoding="utf-8", errors="replace"), pattern_id)


def place_centered(cells: np.ndarray, height: int, width: int) -> np.ndarray:
    """A new ``(height, width)`` board with the pattern centered; it must fit."""
    pattern_height, pattern_width = cells.shape
    if pattern_height > height or pattern_width > width:
        raise ValueError(
            f"pattern is {pattern_width}x{pattern_height}; the board is {width}x{height}"
        )
    board = np.zeros((height, width), dtype=np.uint8)
    top = (height - pattern_height) // 2
    left = (width - pattern_width) // 2
    board[top : top + pattern_height, left : left + pattern_width] = cells
    return board


def random_board(height: int, width: int, density_percent: int, seed: int) -> np.ndarray:
    """Each cell alive with probability ``density_percent / 100``; same seed, same board."""
    rng = np.random.default_rng(seed)
    return (rng.random((height, width)) < density_percent / 100.0).astype(np.uint8)


def random_states(height: int, width: int, states: int, seed: int) -> np.ndarray:
    """Each cell one of ``states`` states, uniformly; same seed, same board (D-032)."""
    rng = np.random.default_rng(seed)
    return rng.integers(0, states, (height, width)).astype(np.uint8)


def place_row(cells: np.ndarray, height: int, width: int) -> np.ndarray:
    """A new board with a one-row pattern centered on the bottom row, the newest of
    an elementary run (D-048, D-049); it must fit."""
    pattern_height, pattern_width = cells.shape
    if pattern_height > 1:
        raise ValueError(f"an elementary pattern is one row, not {pattern_height}")
    if pattern_width > width:
        raise ValueError(f"pattern is {pattern_width} cells wide; the board is {width}")
    board = np.zeros((height, width), dtype=np.uint8)
    left = (width - pattern_width) // 2
    board[height - 1, left : left + pattern_width] = cells.reshape(-1)
    return board


def one_cell_row(height: int, width: int) -> np.ndarray:
    """A board with only the bottom row's middle cell alive (D-048)."""
    board = np.zeros((height, width), dtype=np.uint8)
    board[height - 1, width // 2] = 1
    return board


def random_row(height: int, width: int, density_percent: int, seed: int) -> np.ndarray:
    """A board whose bottom row is alive at ``density_percent`` by seed (D-048); the
    rows above start dead. Same seed, same row."""
    rng = np.random.default_rng(seed)
    board = np.zeros((height, width), dtype=np.uint8)
    board[height - 1] = rng.random(width) < density_percent / 100.0
    return board


def centered_ants(
    ants: tuple[tuple[int, int, int], ...], pattern_height: int, pattern_width: int, height: int, width: int
) -> list[tuple[int, int, int]]:
    """A pattern's ants moved with it by ``place_centered`` (D-044)."""
    top = (height - pattern_height) // 2
    left = (width - pattern_width) // 2
    return [(x + left, y + top, heading) for x, y, heading in ants]


def random_ants(count: int, height: int, width: int, seed: int) -> list[tuple[int, int, int]]:
    """Ant 1 at the center facing up (the classic start), the others at seeded
    random cells and headings (D-043), each on its own cell (M8 review: the editor
    shows one ant per cell); same seed, same ants."""
    rng = np.random.default_rng(seed)
    ants = [(width // 2, height // 2, 0)]
    taken = {(width // 2, height // 2)}
    while len(ants) < count:
        x, y, heading = (int(value) for value in rng.integers(0, (width, height, 4)))
        if (x, y) not in taken:
            taken.add((x, y))
            ants.append((x, y, heading))
    return ants
