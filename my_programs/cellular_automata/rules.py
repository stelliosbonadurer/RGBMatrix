"""Life-like rules in B/S notation, the presets, and the next-state lookup table."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

PRESETS = {
    "life": "B3/S23",
    "highlife": "B36/S23",
    "day-and-night": "B3678/S34678",
    "seeds": "B2/S",
    "maze": "B3/S12345",
}

_BIRTH_FIRST = re.compile(r"^B([0-9]*)/S([0-9]*)$", re.IGNORECASE)
_SURVIVE_FIRST = re.compile(r"^S([0-9]*)/B([0-9]*)$", re.IGNORECASE)
# The older "survive/birth" digits-only form, for example "23/3".
_DIGITS_ONLY = re.compile(r"^([0-9]*)/([0-9]*)$")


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


def _counts(digits: str, part: str, text: str) -> frozenset[int]:
    if "9" in digits:
        raise ValueError(f"invalid Life-like rule {text!r}: {part} count 9 is impossible")
    if len(set(digits)) != len(digits):
        raise ValueError(f"invalid Life-like rule {text!r}: repeated {part} count")
    return frozenset(int(d) for d in digits)


def parse_rule(text: str) -> LifeRule:
    """A preset name, ``B3/S23``, ``S23/B3``, or ``23/3``; case and spaces ignored."""
    cleaned = text.strip().replace(" ", "")
    preset = PRESETS.get(cleaned.lower())
    if preset is not None:
        cleaned = preset
    for pattern, birth_group in ((_BIRTH_FIRST, 1), (_SURVIVE_FIRST, 2), (_DIGITS_ONLY, 2)):
        match = pattern.match(cleaned)
        if match:
            survive_group = 3 - birth_group
            return LifeRule(
                birth=_counts(match.group(birth_group), "birth", text),
                survive=_counts(match.group(survive_group), "survival", text),
            )
    names = ", ".join(PRESETS)
    raise ValueError(
        f"invalid Life-like rule {text!r}: use B<digits>/S<digits> or one of {names}"
    )
