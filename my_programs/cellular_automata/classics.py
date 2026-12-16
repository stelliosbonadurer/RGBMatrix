"""Classic Life patterns kept as RLE in the package (the ``.lif`` files stay unchanged).

None of the jslife files that fit 64x64 is a classic gun or methuselah, so these are
added under ``classic/`` ids. Each one's reference behavior is pinned in
tests/test_cellular_automata_patterns.py.
"""

from __future__ import annotations

CLASSICS: dict[str, str] = {
    "classic/glider": "x = 3, y = 3, rule = B3/S23\nbob$2bo$3o!",
    "classic/lwss": "x = 5, y = 4, rule = B3/S23\nbo2bo$o4b$o3bo$4o!",
    "classic/gosper-gun": (
        "x = 36, y = 9, rule = B3/S23\n"
        "24bo$22bobo$12b2o6b2o12b2o$11bo3bo4b2o12b2o$2o8bo5bo3b2o$"
        "2o8bo3bob2o4bobo$10bo5bo7bo$11bo3bo$12b2o!"
    ),
    "classic/r-pentomino": "x = 3, y = 3, rule = B3/S23\nb2o$2ob$bo!",
    "classic/acorn": "x = 7, y = 3, rule = B3/S23\nbo5b$3bo3b$2o2b3o!",
    "classic/diehard": "x = 8, y = 3, rule = B3/S23\n6bob$2o6b$bo3b3o!",
    "classic/pulsar": (
        "x = 13, y = 13, rule = B3/S23\n"
        "2b3o3b3o2$o4bobo4bo$o4bobo4bo$o4bobo4bo$2b3o3b3o2$2b3o3b3o$"
        "o4bobo4bo$o4bobo4bo$o4bobo4bo2$2b3o3b3o!"
    ),
    "classic/pentadecathlon": "x = 10, y = 3, rule = B3/S23\n2bo4bo2b$2ob4ob2o$2bo4bo!",
}
