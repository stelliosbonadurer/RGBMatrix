"""Palettes and age colors (cellular-automata M5, D-009, D-027, D-028).

NumPy-free: the controller checks custom palettes with :func:`check_palette`
before a save, and the page holds a copy of :data:`BUILTIN` (pinned by
tests/test_web_pages.py).

A palette gives five roles: ``dead`` (the background), ``alive``, and for age mode
``newborn`` and ``old`` (an alive cell shifts from one to the other over
:data:`AGE_SPAN` generations) and ``trail`` (a cell that just died, fading to
``dead`` over :data:`TRAIL_GENERATIONS`).

The age byte (``history.HistoryRing.ages``): 0 is dead with no trail; 1 to
``TRAIL_GENERATIONS`` is dead that many generations ago; ``ALIVE_BASE`` and up is
alive, age 1 at ``ALIVE_BASE``, capped at 255.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

Color = tuple[int, int, int]

ROLES = ("dead", "alive", "newborn", "old", "trail")
TRAIL_GENERATIONS = 4
ALIVE_BASE = TRAIL_GENERATIONS + 1
AGE_SPAN = 32
CUSTOM = "custom"

# Built-in palettes per automaton, as #rrggbb (D-016 keeps white, green, amber and
# their alive colors). The launch choices are these names plus ``custom``.
BUILTIN: dict[str, dict[str, dict[str, str]]] = {
    "life": {
        "white": {"dead": "#000000", "alive": "#ffffff", "newborn": "#ffffff", "old": "#3c64ff", "trail": "#323246"},
        "green": {"dead": "#000000", "alive": "#00ff40", "newborn": "#b4ff50", "old": "#006a3a", "trail": "#00401e"},
        "amber": {"dead": "#000000", "alive": "#ff9600", "newborn": "#ffdc82", "old": "#b43200", "trail": "#4b1e00"},
        "ember": {"dead": "#000000", "alive": "#ff5a1e", "newborn": "#fff08c", "old": "#8c0a2a", "trail": "#461400"},
    },
}
# A new Custom palette starts as a copy of this one.
CUSTOM_DEFAULT: dict[str, dict[str, str]] = {"life": dict(BUILTIN["life"]["white"])}

_HEX = re.compile(r"^#[0-9a-f]{6}$")


def parse_hex(text: str) -> Color:
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def check_palette(colors: Any, where: str = "palette") -> dict[str, str]:
    """Exactly the five roles, each ``#rrggbb`` in lower case; ``ValueError`` if not."""
    if not isinstance(colors, Mapping) or set(colors) != set(ROLES):
        raise ValueError(f"{where} must give exactly {', '.join(ROLES)}")
    for role in ROLES:
        value = colors[role]
        if not isinstance(value, str) or not _HEX.match(value):
            raise ValueError(f"{where} {role} must be a color like #ff9600")
    return {role: colors[role] for role in ROLES}


def palette_names(automaton: str) -> tuple[str, ...]:
    return (*BUILTIN[automaton], CUSTOM)


def resolve(automaton: str, name: str, custom: Mapping[str, str] | None = None) -> dict[str, Color]:
    """The five roles as RGB; ``custom`` is the saved Custom palette, if any."""
    if name == CUSTOM:
        colors = check_palette(custom if custom is not None else CUSTOM_DEFAULT[automaton])
    elif name in BUILTIN[automaton]:
        colors = BUILTIN[automaton][name]
    else:
        raise ValueError(f"unknown palette {name!r}; choose one of {', '.join(palette_names(automaton))}")
    return {role: parse_hex(colors[role]) for role in ROLES}


def _mix(a: Color, b: Color, t: float) -> Color:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))  # type: ignore[return-value]


def color_table(colors: Mapping[str, Color], age_mode: bool) -> list[Color | None]:
    """Color per age byte (256 entries); None means the background (not drawn).

    Without age mode every alive value is ``alive`` and trails aren't drawn.
    """
    table: list[Color | None] = [None] * 256
    for value in range(ALIVE_BASE, 256):
        if age_mode:
            age = value - ALIVE_BASE + 1
            table[value] = _mix(colors["newborn"], colors["old"], min(age - 1, AGE_SPAN - 1) / (AGE_SPAN - 1))
        else:
            table[value] = colors["alive"]
    if age_mode:
        for since in range(1, TRAIL_GENERATIONS + 1):
            color = _mix(colors["trail"], colors["dead"], (since - 1) / TRAIL_GENERATIONS)
            table[since] = None if color == colors["dead"] else color
    return table
