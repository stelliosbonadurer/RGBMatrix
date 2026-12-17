"""Wireworld's starter circuits (cellular-automata M7, D-038), as Golly RLE.

States: ``.`` empty, ``A`` electron head, ``B`` electron tail, ``C`` wire. Each
circuit's behavior is pinned in tests/test_cellular_automata_wireworld.py:

- ``clock``: a 12-cell loop with one electron; its 40-cell output wire carries an
  electron every 12 generations.
- ``diode``: a clock feeds a split. The top branch passes a forward diode, so its
  far end sees every electron; the bottom branch meets a reversed diode, and nothing
  gets past it.
- ``or-gate``: period-12 and period-18 clocks feed an OR junction. The output
  carries every pulse of either input. The clocks start in phase, so their pulses
  arrive together or at least 6 generations apart; pulses 1 or 2 generations apart
  would merge into one.
"""

from __future__ import annotations

from .rule_notation import STARTER_NAMES

STARTERS: dict[str, str] = {
    "clock": "x = 46, y = 3, rule = WireWorld\n.CBA2C$C5.40C$.5C!",
    "diode": (
        "x = 46, y = 11, rule = WireWorld\n"
        "24.2C$13.12C.20C$12.C11.2C$12.C$.CBA2C6.C$C5.6C$.5C6.C$12.C$12.C12.2C$"
        "13.12C.20C$25.2C!"
    ),
    "or-gate": (
        "x = 46, y = 13, rule = WireWorld\n"
        ".CBA2C$C5.15C$.5C15.C$22.C$23.3C$26.C$25.21C$26.C$23.3C$22.C$.CBA5C12.C$"
        "C8.12C$.8C!"
    ),
}
assert tuple(STARTERS) == STARTER_NAMES
