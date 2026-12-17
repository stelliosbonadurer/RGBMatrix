"""Palettes and age colors (cellular-automata M5 to M9, D-009, D-027, D-028, D-033, D-039, D-045, D-050).

NumPy-free: the controller checks custom palettes with :func:`check_palette`
before a save, and the page holds a copy of :data:`BUILTIN`, :data:`AUTOMATON_ROLES`,
and the cyclic sampling (pinned by tests/test_web_pages.py).

Each automaton's palettes give its own roles (:data:`AUTOMATON_ROLES`). Life's five:
``dead`` (the background), ``alive``, and for age mode ``newborn`` and ``old`` (an
alive cell shifts from one to the other over :data:`AGE_SPAN` generations) and
``trail`` (a cell that just died, fading to ``dead`` over :data:`TRAIL_GENERATIONS`).
Brian's Brain: ``dead``, ``firing``, ``dying``, and ``trail`` (age mode: a cell that
stopped dying fades out). Cyclic: four gradient stops; a run with N colors samples
the loop stop 1 → 2 → 3 → 4 → 1 at N even steps (:func:`cyclic_colors`), and state 0
is the background. Wireworld (D-039): ``dead``, ``head``, ``tail``, and ``wire``.
Langton's Ant (D-045): ``dead``, then colors 1 to n-1 evenly from ``first`` to
``last`` (:func:`ant_colors`), and ``ant``, drawn over the ant's cell. The 1-D
elementary rules (D-050): ``dead`` and ``alive``. Only Life and Brian's Brain have
an age mode.

The age byte (``history.HistoryRing.ages``): 0 is dead with no trail; 1 to
``TRAIL_GENERATIONS`` is dead that many generations ago; ``ALIVE_BASE`` and up is
alive, age 1 at ``ALIVE_BASE``, capped at 255.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

Color = tuple[int, int, int]

# Life's roles (the M5 name), then every automaton's.
ROLES = ("dead", "alive", "newborn", "old", "trail")
BRAIN_ROLES = ("dead", "firing", "dying", "trail")
CYCLIC_ROLES = ("stop1", "stop2", "stop3", "stop4")
WIRE_ROLES = ("dead", "head", "tail", "wire")
ANT_ROLES = ("dead", "first", "last", "ant")
ELEMENTARY_ROLES = ("dead", "alive")
AUTOMATON_ROLES: dict[str, tuple[str, ...]] = {
    "life": ROLES,
    "brians-brain": BRAIN_ROLES,
    "cyclic": CYCLIC_ROLES,
    "wireworld": WIRE_ROLES,
    "langtons-ant": ANT_ROLES,
    "elementary": ELEMENTARY_ROLES,
}
# Automata with an age mode (D-009); the others draw plain whatever it says.
AGE_MODE_AUTOMATA = frozenset({"life", "brians-brain"})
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
    "brians-brain": {
        "electric": {"dead": "#000000", "firing": "#ffffff", "dying": "#3c64ff", "trail": "#141e50"},
        "flame": {"dead": "#000000", "firing": "#fff08c", "dying": "#ff5a1e", "trail": "#461400"},
        "neon": {"dead": "#000000", "firing": "#4de7ff", "dying": "#ff4fa3", "trail": "#2a0a3a"},
    },
    "cyclic": {
        "rainbow": {"stop1": "#ff0000", "stop2": "#ffd000", "stop3": "#00e0ff", "stop4": "#a000ff"},
        "ocean": {"stop1": "#000c30", "stop2": "#0050b0", "stop3": "#00c8ff", "stop4": "#c0fff0"},
        "sunset": {"stop1": "#1a0033", "stop2": "#a0105a", "stop3": "#ff7030", "stop4": "#ffe080"},
    },
    # The wire is always lit, so it is dimmer than the electrons (D-039).
    "wireworld": {
        "classic": {"dead": "#000000", "head": "#3c78ff", "tail": "#ff3c28", "wire": "#8c6400"},
        "copper": {"dead": "#000000", "head": "#ffffff", "tail": "#ffb070", "wire": "#6e3214"},
        "circuit": {"dead": "#000000", "head": "#ffff64", "tail": "#3cff78", "wire": "#0a5028"},
    },
    # The ant stands out from every color it leaves behind (D-045).
    "langtons-ant": {
        "mono": {"dead": "#000000", "first": "#ffffff", "last": "#465a82", "ant": "#ff2828"},
        "heat": {"dead": "#000000", "first": "#ffd23c", "last": "#a0141e", "ant": "#3cdcff"},
        "aurora": {"dead": "#000000", "first": "#28e6b4", "last": "#7828dc", "ant": "#ffffff"},
    },
    "elementary": {
        "snow": {"dead": "#000000", "alive": "#ffffff"},
        "phosphor": {"dead": "#000000", "alive": "#3cff78"},
        "rose": {"dead": "#000000", "alive": "#ff6eb4"},
    },
}
# A new Custom palette starts as a copy of the automaton's first built-in.
CUSTOM_DEFAULT: dict[str, dict[str, str]] = {
    automaton: dict(next(iter(palettes.values()))) for automaton, palettes in BUILTIN.items()
}

_HEX = re.compile(r"^#[0-9a-f]{6}$")


def parse_hex(text: str) -> Color:
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def check_palette(colors: Any, where: str = "palette", roles: tuple[str, ...] = ROLES) -> dict[str, str]:
    """Exactly ``roles``, each ``#rrggbb`` in lower case; ``ValueError`` if not."""
    if not isinstance(colors, Mapping) or set(colors) != set(roles):
        raise ValueError(f"{where} must give exactly {', '.join(roles)}")
    for role in roles:
        value = colors[role]
        if not isinstance(value, str) or not _HEX.match(value):
            raise ValueError(f"{where} {role} must be a color like #ff9600")
    return {role: colors[role] for role in roles}


def palette_names(automaton: str) -> tuple[str, ...]:
    return (*BUILTIN[automaton], CUSTOM)


def all_palette_names() -> tuple[str, ...]:
    """Every automaton's built-ins in order, then ``custom``: the launch choices."""
    names: list[str] = []
    for palettes in BUILTIN.values():
        names.extend(name for name in palettes if name not in names)
    return (*names, CUSTOM)


def resolve(automaton: str, name: str, custom: Mapping[str, str] | None = None) -> dict[str, Color]:
    """The automaton's roles as RGB; ``custom`` is the saved Custom palette, if any."""
    roles = AUTOMATON_ROLES[automaton]
    if name == CUSTOM:
        colors = check_palette(custom if custom is not None else CUSTOM_DEFAULT[automaton], roles=roles)
    elif name in BUILTIN[automaton]:
        colors = BUILTIN[automaton][name]
    else:
        raise ValueError(f"unknown palette {name!r}; choose one of {', '.join(palette_names(automaton))}")
    return {role: parse_hex(colors[role]) for role in roles}


def cyclic_colors(stops: Mapping[str, Color], count: int) -> list[Color]:
    """``count`` colors evenly around the loop of the four stops (D-033)."""
    ring = [stops[role] for role in CYCLIC_ROLES]
    colors = []
    for state in range(count):
        position = state * len(ring) / count
        index = int(position)
        colors.append(_mix(ring[index], ring[(index + 1) % len(ring)], position - index))
    return colors


def ant_colors(colors: Mapping[str, Color], count: int) -> list[Color]:
    """Colors 1 to ``count - 1`` of an ant run, evenly from ``first`` to ``last`` (D-045)."""
    span = count - 2
    return [_mix(colors["first"], colors["last"], (state - 1) / span if span else 0.0) for state in range(1, count)]


def state_colors(automaton: str, colors: Mapping[str, Color], states: int) -> list[Color]:
    """The plain color of each state, 0 first (state 0 is the background)."""
    if automaton == "cyclic":
        return cyclic_colors(colors, states)
    if automaton == "langtons-ant":
        return [colors["dead"], *ant_colors(colors, states)]
    if automaton == "brians-brain":
        return [colors["dead"], colors["firing"], colors["dying"]]
    if automaton == "wireworld":
        return [colors["dead"], colors["head"], colors["tail"], colors["wire"]]
    return [colors["dead"], colors["alive"]]


def render_plan(
    automaton: str, colors: Mapping[str, Color], age_mode: bool, states: int
) -> tuple[Color, list[Color | None], bool]:
    """``(background, table, ages)``: draw the age bytes with ``table`` when ``ages``,
    else the board. None in the table means the background (not drawn)."""
    if age_mode and automaton == "life":
        return colors["dead"], color_table(colors, True), True
    if age_mode and automaton == "brians-brain":
        return colors["dead"], brain_age_table(colors), True
    plain = state_colors(automaton, colors, states)
    table: list[Color | None] = [None, *plain[1:]]
    return plain[0], table, False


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
        _trail(table, colors)
    return table


def _trail(table: list[Color | None], colors: Mapping[str, Color]) -> None:
    for since in range(1, TRAIL_GENERATIONS + 1):
        color = _mix(colors["trail"], colors["dead"], (since - 1) / TRAIL_GENERATIONS)
        table[since] = None if color == colors["dead"] else color


def brain_age_table(colors: Mapping[str, Color]) -> list[Color | None]:
    """Brian's Brain in age mode (D-031): firing and dying at ``ALIVE_BASE`` and the
    byte after it (``engine``), and the trail of a cell that stopped dying."""
    table: list[Color | None] = [None] * 256
    table[ALIVE_BASE] = colors["firing"]
    table[ALIVE_BASE + 1] = colors["dying"]
    _trail(table, colors)
    return table
