#!/usr/bin/env python3
"""Time the legacy ``update_grid`` + ``draw_grid`` on the panel (M1 perf baseline).

Loads ``my_programs/legacy_scripts/gameoflife.py`` unchanged. That file imports
upstream ``samplebase`` (not in this repository) only for its ``SampleBase`` class,
which the two timed functions don't use, so a stand-in module satisfies the import.
The start board is the same seeded random board the new entry point builds. Legacy
``draw_grid`` swaps inside itself, so its swap time is part of "draw" here.
"""

from __future__ import annotations

import argparse
import importlib.util
import platform
import signal
import sys
import time
import types
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROGRAMS_ROOT = PROJECT_ROOT / "my_programs"
for import_root in (PROJECT_ROOT, PROGRAMS_ROOT):
    value = str(import_root)
    if value not in sys.path:
        sys.path.insert(0, value)

import numpy as np

from cellular_automata.library import random_board
from cellular_automata.main import DEFAULT_DENSITY
from cellular_automata.timing import TimingRecorder
from dsa_visualizations.native_matrix import NativeMatrixApp

LEGACY_PATH = PROGRAMS_ROOT / "legacy_scripts" / "gameoflife.py"


def load_legacy_module(path: Path = LEGACY_PATH) -> types.ModuleType:
    if "samplebase" not in sys.modules:
        stand_in = types.ModuleType("samplebase")
        stand_in.SampleBase = object
        sys.modules["samplebase"] = stand_in
    spec = importlib.util.spec_from_file_location("legacy_gameoflife", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_baseline(
    legacy: types.ModuleType,
    matrix,
    canvas,
    grid: list[list[int]],
    generations: int,
    recorder: TimingRecorder,
    clock=time.perf_counter,
) -> list[list[int]]:
    """Unpaced: update then draw, ``generations`` times, as fast as legacy runs."""
    owner = types.SimpleNamespace(matrix=matrix)
    for _ in range(generations):
        started = clock()
        grid = legacy.update_grid(owner, grid)
        updated = clock()
        legacy.draw_grid(owner, grid, canvas)
        drawn = clock()
        live = sum(map(sum, grid))
        recorder.record(started, updated - started, drawn - updated, 0.0, live)
    return grid


def _request_exit(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    app.parser.add_argument("--generations", type=int, default=300)
    app.parser.add_argument("--density", type=int, default=DEFAULT_DENSITY)
    app.parser.add_argument("--seed", type=int, default=1)
    app.parser.add_argument("--timing-out", required=True)
    args = app.process_args()

    legacy = load_legacy_module()
    timing_stream = open(args.timing_out, "w", encoding="utf-8")
    if not app.initialize_matrix():
        app.parser.print_help()
        return 1
    board = random_board(app.height, app.width, args.density, args.seed)
    recorder = TimingRecorder(timing_stream)
    print(
        f"Legacy baseline: random {args.density}% seed {args.seed}, "
        f"{args.generations} generations unpaced"
    )
    signal.signal(signal.SIGTERM, _request_exit)
    try:
        run_baseline(legacy, app.matrix, app.canvas, board.tolist(), args.generations, recorder)
    except KeyboardInterrupt:
        pass
    # A second signal while the timing JSON is written would truncate it.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    summary = recorder.finish(
        {
            "program": "legacy_gameoflife_baseline",
            "legacy_path": str(LEGACY_PATH.relative_to(PROJECT_ROOT)),
            "seed": args.seed,
            "density": args.density,
            "width": app.width,
            "height": app.height,
            "draw_includes_swap": True,
            "python": platform.python_version(),
            "numpy": np.__version__,
        }
    )
    timing_stream.close()
    print(f"Timing: {summary['generations']} generations, total_ms {summary['total_ms']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
