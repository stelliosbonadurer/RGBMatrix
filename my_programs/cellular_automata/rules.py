"""The automata's rules and their next-state lookup tables (D-010, D-030 to D-032, D-036, D-041, D-047).

Each rule names its ``automaton``, its number of ``states``, its ``notation`` (the
snapshot's ``rule``), and a ``table()`` the engine indexes. ``engine.Engine`` picks
the kernel that builds the index from ``automaton``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rule_notation import (
    ANT_TURNS,
    BRIANS_BRAIN,
    BRIANS_BRAIN_NOTATION,
    CYCLIC,
    ELEMENTARY,
    LANGTONS_ANT,
    LIFE,
    PRESETS,
    WIREWORLD,
    WIREWORLD_NOTATION,
    check_ant_rule,
    check_cyclic,
    check_elementary_rule,
    cyclic_notation,
    elementary_notation,
    parse_counts,
)

__all__ = ["PRESETS", "AntRule", "BrainRule", "CyclicRule", "ElementaryRule", "LifeRule", "WireRule", "parse_rule"]


@dataclass(frozen=True)
class LifeRule:
    """Birth and survival neighbor counts, 0-8 each."""

    birth: frozenset[int]
    survive: frozenset[int]

    automaton = LIFE
    states = 2

    @property
    def notation(self) -> str:
        born = "".join(str(n) for n in sorted(self.birth))
        kept = "".join(str(n) for n in sorted(self.survive))
        return f"B{born}/S{kept}"

    def table(self) -> np.ndarray:
        """Next state indexed by ``state * 9 + live_neighbors`` (18 entries)."""
        table = np.zeros(18, dtype=np.uint8)
        for count in self.birth:
            table[count] = 1
        for count in self.survive:
            table[9 + count] = 1
        return table


@dataclass(frozen=True)
class BrainRule:
    """Brian's Brain (D-031): 0 off, 1 firing, 2 dying; Moore neighbors."""

    automaton = BRIANS_BRAIN
    states = 3
    notation = BRIANS_BRAIN_NOTATION

    def table(self) -> np.ndarray:
        """Next state indexed by ``state * 9 + firing_neighbors`` (27 entries)."""
        table = np.zeros(27, dtype=np.uint8)
        table[2] = 1  # off with exactly two firing neighbors fires
        table[9:18] = 2  # firing starts dying
        return table  # dying turns off


@dataclass(frozen=True)
class CyclicRule:
    """The cyclic automaton (D-032): state k moves to k+1 (mod ``colors``) when at
    least ``threshold`` neighbors already hold k+1."""

    colors: int
    threshold: int
    neighborhood: str = "von-neumann"

    automaton = CYCLIC

    def __post_init__(self) -> None:
        check_cyclic(self.colors, self.threshold, self.neighborhood)

    @property
    def states(self) -> int:
        return self.colors

    @property
    def notation(self) -> str:
        return cyclic_notation(self.colors, self.threshold, self.neighborhood)

    def table(self) -> np.ndarray:
        """Next state indexed by ``state * 2 + advances`` (2 * colors entries)."""
        table = np.zeros(2 * self.colors, dtype=np.uint8)
        for state in range(self.colors):
            table[2 * state] = state
            table[2 * state + 1] = (state + 1) % self.colors
        return table


@dataclass(frozen=True)
class WireRule:
    """Wireworld (D-036): 0 empty, 1 electron head, 2 electron tail, 3 wire; Moore
    neighbors. A wire cell becomes a head when 1 or 2 neighbors are heads."""

    automaton = WIREWORLD
    states = 4
    notation = WIREWORLD_NOTATION

    def table(self) -> np.ndarray:
        """Next state indexed by ``state * 9 + head_neighbors`` (36 entries)."""
        table = np.zeros(36, dtype=np.uint8)
        table[9:18] = 2  # a head becomes a tail
        table[18:27] = 3  # a tail becomes wire
        table[27:36] = 3
        table[28] = table[29] = 1  # wire with one or two head neighbors
        return table  # empty stays empty


@dataclass(frozen=True)
class AntRule:
    """Langton's Ant and turmites (D-041): on color k an ant turns by ``turns[k]``
    (L, R, N, U), advances the cell to color k+1 (mod the rule's length), and steps
    forward. The engine moves the ants itself; ``table()`` is the next color."""

    turns: str = "RL"

    automaton = LANGTONS_ANT

    def __post_init__(self) -> None:
        object.__setattr__(self, "turns", check_ant_rule(self.turns))

    @property
    def states(self) -> int:
        return len(self.turns)

    @property
    def notation(self) -> str:
        return self.turns

    def turn_steps(self) -> tuple[int, ...]:
        """Quarter turns clockwise per color: R 1, U 2, L 3, N 0."""
        return tuple(ANT_TURNS[letter] for letter in self.turns)

    def table(self) -> np.ndarray:
        """The next color of a cell an ant leaves, indexed by its color."""
        return ((np.arange(self.states) + 1) % self.states).astype(np.uint8)


@dataclass(frozen=True)
class ElementaryRule:
    """A 1-D elementary rule (D-047), Wolfram's number 0-255: a cell's next state is
    bit ``4 * left + 2 * self + right`` of it. The engine computes the newest row and
    scrolls the older ones up; ``table()`` is the next state per neighborhood."""

    number: int = 30

    automaton = ELEMENTARY
    states = 2

    def __post_init__(self) -> None:
        check_elementary_rule(self.number)

    @property
    def notation(self) -> str:
        return elementary_notation(self.number)

    def table(self) -> np.ndarray:
        """The next state indexed by ``4 * left + 2 * self + right`` (8 entries)."""
        return np.array([(self.number >> index) & 1 for index in range(8)], dtype=np.uint8)


def parse_rule(text: str) -> LifeRule:
    """A preset name, ``B3/S23``, ``S23/B3``, or ``23/3``; case and spaces ignored."""
    birth, survive = parse_counts(text)
    return LifeRule(birth=birth, survive=survive)
