"""Rule notation, presets, and the automata's fixed facts, without NumPy.

The controller checks a custom rule at launch with ``parse_counts`` and a cyclic
threshold with :data:`NEIGHBORHOOD_SIZES`, and it must not import NumPy
(tests/test_import_boundaries.py). ``rules`` builds on it.
"""

from __future__ import annotations

import re

PRESETS = {
    "life": "B3/S23",
    "highlife": "B36/S23",
    "day-and-night": "B3678/S34678",
    "seeds": "B2/S",
    "maze": "B3/S12345",
}

# Automata (D-030): the launch ids, in the page's order.
LIFE = "life"
BRIANS_BRAIN = "brians-brain"
CYCLIC = "cyclic"
WIREWORLD = "wireworld"
LANGTONS_ANT = "langtons-ant"
ELEMENTARY = "elementary"
AUTOMATA = (LIFE, BRIANS_BRAIN, CYCLIC, WIREWORLD, LANGTONS_ANT, ELEMENTARY)

# Brian's Brain in Generations notation (D-031).
BRIANS_BRAIN_NOTATION = "B2/S/C3"
# Wireworld by Golly's rule name (D-036).
WIREWORLD_NOTATION = "WireWorld"

# Langton's Ant and turmites (D-041): a turn per color, L left, R right, N none,
# U around; 2-16 letters (the frame codec's 16 states). Ants per board (D-042).
ANT_TURNS = {"L": 3, "R": 1, "N": 0, "U": 2}
ANT_RULE_LENGTH = (2, 16)
MAX_ANTS = 16
# Headings, clockwise from up (D-041), as RLE ``#ant`` letters (D-044).
ANT_HEADINGS = "NESW"


def check_ant_rule(text: str) -> str:
    """The turn string in upper case; ``ValueError`` unless it is 2-16 of L, R, N, U."""
    if not isinstance(text, str):
        raise ValueError("the ant's turn rule must be text like RL or LLRR")
    rule = text.strip().upper()
    low, high = ANT_RULE_LENGTH
    if not low <= len(rule) <= high or any(letter not in ANT_TURNS for letter in rule):
        raise ValueError(
            f"invalid turn rule {text!r}: use {low}-{high} letters L, R, N (no turn), or U (U-turn), "
            "one per color, like RL or LLRR"
        )
    return rule


# The 1-D elementary rules (D-047): Wolfram's rule numbers, written as Golly does.
ELEMENTARY_RULES = (0, 255)


def check_elementary_rule(number: int) -> int:
    """The rule number; ``ValueError`` unless it is a whole number 0-255."""
    low, high = ELEMENTARY_RULES
    if type(number) is not int or not low <= number <= high:
        raise ValueError(f"an elementary rule is a number {low}-{high}, not {number!r}")
    return number


def elementary_notation(number: int) -> str:
    return f"W{number}"


# Wireworld's starter circuits (D-038), the ``starter`` choices; the RLE is
# ``starters.STARTERS`` (pinned by a test).
STARTER_NAMES = ("clock", "diode", "or-gate")


def _starts_of(automaton: str) -> str:
    """The starts an automaton has, for a refusal's message."""
    if automaton == WIREWORLD:
        return "a starter circuit or a saved pattern"
    if automaton == ELEMENTARY:
        return "one cell, a random row, or a saved pattern"
    if automaton == LIFE:
        return "random, the library, or a saved pattern"
    return "random or a saved pattern"


def check_start(automaton: str, start: str) -> None:
    """``ValueError`` for a start the automaton has no board for (D-034, D-037, D-048).

    The library holds Life patterns; the starter circuits are Wireworld's, and
    Wireworld has no random start (a random soup is not a circuit); the one-cell
    start is the elementary rules' (a 1-D row from one live cell).
    """
    if start == "library" and automaton != LIFE:
        raise ValueError(f"the library holds Life patterns; start {automaton} from {_starts_of(automaton)}")
    if start == "starter" and automaton != WIREWORLD:
        raise ValueError(f"starter circuits are Wireworld's; start {automaton} from {_starts_of(automaton)}")
    if start == "one-cell" and automaton != ELEMENTARY:
        raise ValueError(
            f"the one-cell start is for the 1-D elementary rules; start {automaton} from {_starts_of(automaton)}"
        )
    if start == "random" and automaton == WIREWORLD:
        raise ValueError(
            "Wireworld has no random start; start from a starter circuit or a saved pattern"
        )

# Cyclic neighborhoods (D-032): neighbors per cell at range 1.
NEIGHBORHOOD_SIZES = {"von-neumann": 4, "moore": 8}
CYCLIC_COLORS_RANGE = (3, 16)


def cyclic_notation(colors: int, threshold: int, neighborhood: str) -> str:
    """Range/threshold/colors/neighborhood, as Mirek's Cellebration writes it."""
    return f"R1/T{threshold}/C{colors}/{'NN' if neighborhood == 'von-neumann' else 'NM'}"


def check_cyclic(colors: int, threshold: int, neighborhood: str) -> None:
    """``ValueError`` for cyclic options the engine can't run."""
    low, high = CYCLIC_COLORS_RANGE
    if not low <= colors <= high:
        raise ValueError(f"the cyclic automaton has {low}-{high} colors, not {colors}")
    size = NEIGHBORHOOD_SIZES.get(neighborhood)
    if size is None:
        raise ValueError(f"unknown neighborhood {neighborhood!r}; use {' or '.join(NEIGHBORHOOD_SIZES)}")
    if not 1 <= threshold <= size:
        raise ValueError(
            f"threshold {threshold} is more than the {size} neighbors of the "
            f"{neighborhood} neighborhood"
            if threshold > size
            else f"threshold must be at least 1, not {threshold}"
        )


_BIRTH_FIRST = re.compile(r"^B([0-9]*)/S([0-9]*)$", re.IGNORECASE)
_SURVIVE_FIRST = re.compile(r"^S([0-9]*)/B([0-9]*)$", re.IGNORECASE)
# The older "survive/birth" digits-only form, for example "23/3".
_DIGITS_ONLY = re.compile(r"^([0-9]*)/([0-9]*)$")


def _counts(digits: str, part: str, text: str) -> frozenset[int]:
    if "9" in digits:
        raise ValueError(f"invalid Life-like rule {text!r}: {part} count 9 is impossible")
    if len(set(digits)) != len(digits):
        raise ValueError(f"invalid Life-like rule {text!r}: repeated {part} count")
    return frozenset(int(d) for d in digits)


def parse_counts(text: str) -> tuple[frozenset[int], frozenset[int]]:
    """(birth, survival) counts for a preset name, ``B3/S23``, ``S23/B3``, or ``23/3``.

    Case and spaces are ignored.
    """
    cleaned = text.strip().replace(" ", "")
    preset = PRESETS.get(cleaned.lower())
    if preset is not None:
        cleaned = preset
    for pattern, birth_group in ((_BIRTH_FIRST, 1), (_SURVIVE_FIRST, 2), (_DIGITS_ONLY, 2)):
        match = pattern.match(cleaned)
        if match:
            survive_group = 3 - birth_group
            return (
                _counts(match.group(birth_group), "birth", text),
                _counts(match.group(survive_group), "survival", text),
            )
    names = ", ".join(PRESETS)
    raise ValueError(
        f"invalid Life-like rule {text!r}: use B<digits>/S<digits> or one of {names}"
    )
