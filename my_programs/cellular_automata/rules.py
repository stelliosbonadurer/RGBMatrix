"""Life-like rules in B/S notation, the presets, and the next-state lookup table."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rule_notation import PRESETS, parse_counts

__all__ = ["PRESETS", "LifeRule", "parse_rule"]


@dataclass(frozen=True)
class LifeRule:
    """Birth and survival neighbor counts, 0-8 each."""

    birth: frozenset[int]
    survive: frozenset[int]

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


def parse_rule(text: str) -> LifeRule:
    """A preset name, ``B3/S23``, ``S23/B3``, or ``23/3``; case and spaces ignored."""
    birth, survive = parse_counts(text)
    return LifeRule(birth=birth, survive=survive)
