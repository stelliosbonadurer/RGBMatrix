"""Life-like rule notation and presets, without NumPy.

The controller checks a custom rule at launch with ``parse_counts``, and it must not
import NumPy (tests/test_import_boundaries.py). ``rules.parse_rule`` builds on it.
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
