"""The program config file: saved patterns, tagged by automaton (D-003, D-024).

The controller validates every save with :func:`validate_document` before it is
written (``ProgramFileSpec``), so this module imports no NumPy. The child reads the
same document from ``RGB_MATRIX_PROGRAM_CONFIG`` (or the tracked default) and finds
a saved pattern with :func:`find_pattern`.

Document: ``{"patterns": [{"name": str, "automaton": str, "rle": str}, ...],
"palettes": {automaton: {role: "#rrggbb", ...}}}``. ``palettes`` (M5, D-028) holds
each automaton's Custom palette and may be absent.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any, Mapping

from .palettes import AUTOMATON_ROLES, check_palette
from .rle_text import scan_rle
from .rule_notation import ELEMENTARY, LIFE, parse_counts

DEFAULT_PATH = Path(__file__).resolve().parent / "config" / "ca_config.json"
# Board size the editor and every saved pattern must fit (SCOPE: 64x64 panel).
BOARD_SIZE = 64
MAX_PATTERNS = 64
MAX_NAME_LENGTH = 40
# A dense 64x64 board in RLE stays well under this; the 64 KiB request cap bounds
# the whole file.
MAX_RLE_LENGTH = 16_384
# States per automaton: a saved pattern may use states 0..n-1 (cyclic and Langton's
# Ant: up to 16, checked against the run's colors at launch, D-034, D-041).
AUTOMATON_STATES: dict[str, int] = {
    "life": 2,
    "brians-brain": 3,
    "cyclic": 16,
    "wireworld": 4,
    "langtons-ant": 16,
    "elementary": 2,
}
_PATTERN_FIELDS = frozenset({"name", "automaton", "rle"})


def check_name(name: Any) -> str:
    """A pattern name: 1-40 characters, no outer spaces, no leading '-', no control characters."""
    if not isinstance(name, str) or not name:
        raise ValueError("a pattern name must be a non-empty string")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"pattern name {name[:20]!r}… is longer than {MAX_NAME_LENGTH} characters")
    if name != name.strip():
        raise ValueError(f"pattern name {name!r} starts or ends with a space")
    if name.startswith("-"):
        # It is passed as an argument value; argparse would read it as an option.
        raise ValueError(f"pattern name {name!r} starts with '-'")
    if any(unicodedata.category(char).startswith("C") for char in name):
        raise ValueError(f"pattern name {name!r} contains a control character")
    return name


def _check_pattern(index: int, pattern: Any) -> tuple[str, str]:
    where = f"pattern {index + 1}"
    if not isinstance(pattern, Mapping) or set(pattern) != _PATTERN_FIELDS:
        raise ValueError(f"{where} must have exactly name, automaton, and rle")
    name = check_name(pattern["name"])
    where = f"pattern {name!r}"
    automaton = pattern["automaton"]
    if automaton not in AUTOMATON_STATES:
        raise ValueError(f"{where}: unknown automaton {automaton!r}")
    rle = pattern["rle"]
    if not isinstance(rle, str) or len(rle) > MAX_RLE_LENGTH:
        raise ValueError(f"{where}: rle must be text of at most {MAX_RLE_LENGTH} characters")
    scanned = scan_rle(rle, where)
    # Only Life reads the header's rule (D-010); for the others it is a note (D-034).
    if scanned.rule is not None and automaton == LIFE:
        # The child parses it at launch (D-010); refuse what it can't.
        try:
            parse_counts(scanned.rule)
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from None
    if scanned.width > BOARD_SIZE or scanned.height > BOARD_SIZE:
        raise ValueError(
            f"{where} is {scanned.width}x{scanned.height}; patterns must fit "
            f"{BOARD_SIZE}x{BOARD_SIZE}"
        )
    # A 1-D pattern is one row, the newest of the waterfall (D-049).
    if automaton == ELEMENTARY and scanned.height > 1:
        raise ValueError(f"{where} is {scanned.height} rows high; an elementary pattern is one row")
    states = AUTOMATON_STATES[automaton]
    if scanned.max_state >= states:
        raise ValueError(f"{where} uses state {scanned.max_state}; {automaton} has 0-{states - 1}")
    return automaton, name


def validate_document(document: Any) -> None:
    """Raise ``ValueError`` for a document the program can't use."""
    if not isinstance(document, Mapping) or "patterns" not in document or not set(document) <= {
        "patterns",
        "palettes",
    }:
        raise ValueError("the config must be an object with 'patterns' and optionally 'palettes'")
    palettes = document.get("palettes", {})
    if not isinstance(palettes, Mapping):
        raise ValueError("palettes must be an object")
    for automaton, colors in palettes.items():
        if automaton not in AUTOMATON_STATES:
            raise ValueError(f"palettes: unknown automaton {automaton!r}")
        check_palette(colors, f"the custom {automaton} palette", AUTOMATON_ROLES[automaton])
    patterns = document["patterns"]
    if not isinstance(patterns, list):
        raise ValueError("patterns must be a list")
    if len(patterns) > MAX_PATTERNS:
        raise ValueError(f"at most {MAX_PATTERNS} saved patterns")
    seen: set[tuple[str, str]] = set()
    for index, pattern in enumerate(patterns):
        key = _check_pattern(index, pattern)
        if key in seen:
            raise ValueError(f"two {key[0]} patterns are named {key[1]!r}")
        seen.add(key)


def load_document(override: str | None, path: Path = DEFAULT_PATH) -> dict[str, Any]:
    """The supervisor's validated override when given, else the tracked default."""
    text = override if override is not None else path.read_text(encoding="utf-8")
    document = json.loads(text)
    validate_document(document)
    return document


def find_pattern(document: Mapping[str, Any], automaton: str, name: str) -> Mapping[str, Any]:
    for pattern in document["patterns"]:
        if pattern["automaton"] == automaton and pattern["name"] == name:
            return pattern
    raise ValueError(f"no saved {automaton} pattern named {name!r}; save it on the program page")


def custom_palette(document: Mapping[str, Any], automaton: str) -> Mapping[str, str] | None:
    return document.get("palettes", {}).get(automaton)
