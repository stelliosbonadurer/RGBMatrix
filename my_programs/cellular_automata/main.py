#!/usr/bin/env python3
"""Run a Life-like automaton on the panel from random or a library pattern.

The plain M1 entry point: ``launch_rgbmatrix.py`` lists and starts it. A still board
(a generation equal to the one before) stops stepping and holds that frame, dark
when everything died, until the program is stopped (D-004, D-007).
"""

from __future__ import annotations

import argparse
import platform
import secrets
import signal
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROGRAMS_ROOT = PROJECT_ROOT / "my_programs"
for import_root in (PROJECT_ROOT, PROGRAMS_ROOT):
    value = str(import_root)
    if value not in sys.path:
        sys.path.insert(0, value)

import numpy as np

from cellular_automata.engine import LifeEngine
from cellular_automata.library import build_index, load_pattern, place_centered, random_board
from cellular_automata.render import draw_live_cells
from cellular_automata.rules import PRESETS, LifeRule, parse_rule
from cellular_automata.timing import TimingRecorder
from dsa_visualizations.native_matrix import NativeMatrixApp

# D-012: approved launch defaults.
SPEED_RANGE = (1, 30)
DEFAULT_SPEED = 10
DENSITY_RANGE = (1, 99)
DEFAULT_DENSITY = 30
DEFAULT_RULE = "life"
HOLD_POLL_SECONDS = 0.1


def _bounded_int(name: str, low: int, high: int) -> Callable[[str], int]:
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{name} must be a whole number") from None
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"{name} must be {low}-{high}, got {value}")
        return value

    return parse


def add_arguments(parser: argparse.ArgumentParser) -> None:
    presets = ", ".join(PRESETS)
    parser.add_argument(
        "--rule",
        help=f"Preset ({presets}) or B/S rule such as B36/S23. Default: the "
        "pattern's own rule, or life for a random start.",
    )
    parser.add_argument("--pattern", help="Library pattern id; omit for a random start.")
    parser.add_argument(
        "--density",
        type=_bounded_int("density", *DENSITY_RANGE),
        default=DEFAULT_DENSITY,
        help="Random start: percent of live cells, 1-99 (default 30).",
    )
    parser.add_argument(
        "--seed",
        type=_bounded_int("seed", 0, 2**32 - 1),
        help="Random start: seed; the same seed gives the same run (default: chosen and printed).",
    )
    parser.add_argument(
        "--speed",
        type=_bounded_int("speed", *SPEED_RANGE),
        default=DEFAULT_SPEED,
        help="Generations per second, 1-30 (default 10).",
    )
    parser.add_argument(
        "--list-patterns", action="store_true", help="Print the library pattern ids and exit."
    )
    parser.add_argument(
        "--timing-out",
        help="Write per-generation timing JSON here when the run ends (Pi measurement).",
    )


@dataclass
class StartPlan:
    board: np.ndarray
    rule: LifeRule
    source: str
    seed: int | None = None
    notes: list[str] = field(default_factory=list)


def resolve_start(args: argparse.Namespace, height: int, width: int) -> StartPlan:
    """The first board and the rule (D-010: the pattern's rule unless --rule is given)."""
    if args.pattern:
        pattern = load_pattern(args.pattern)
        board = place_centered(pattern.cells, height, width)
        pattern_rule = parse_rule(pattern.rule or "B3/S23")
        plan = StartPlan(board, pattern_rule, f"pattern {args.pattern}")
        if args.rule:
            plan.rule = parse_rule(args.rule)
            if plan.rule != pattern_rule:
                plan.notes.append(
                    f"--rule {plan.rule.notation} overrides the pattern's {pattern_rule.notation}"
                )
        return plan
    seed = args.seed if args.seed is not None else secrets.randbelow(2**32)
    board = random_board(height, width, args.density, seed)
    rule = parse_rule(args.rule or DEFAULT_RULE)
    return StartPlan(board, rule, f"random {args.density}% seed {seed}", seed=seed)


class Runner:
    """Steps, draws, and swaps one generation per ``tick``; holds on a still board."""

    def __init__(
        self,
        engine: LifeEngine,
        canvas: Any,
        swap: Callable[[Any], Any],
        recorder: TimingRecorder | None = None,
        clock: Callable[[], float] = time.perf_counter,
        log: Callable[[str], None] = print,
    ) -> None:
        self.engine = engine
        self.canvas = canvas
        self._swap = swap
        self._recorder = recorder
        self._clock = clock
        self._log = log
        self.held = False

    def show_current(self) -> None:
        draw_live_cells(self.canvas, self.engine.board)
        self.canvas = self._swap(self.canvas)

    def tick(self) -> bool:
        """One generation; False (and nothing drawn) while holding a still board."""
        if self.held:
            return False
        clock = self._clock
        started = clock()
        still = self.engine.step()
        stepped = clock()
        live = draw_live_cells(self.canvas, self.engine.board)
        drawn = clock()
        self.canvas = self._swap(self.canvas)
        swapped = clock()
        if self._recorder is not None:
            self._recorder.record(started, stepped - started, drawn - stepped, swapped - drawn, live)
        if still:
            self.held = True
            state = "empty" if live == 0 else f"{live} live cells"
            self._log(f"Still board at generation {self.engine.generation} ({state}); holding it.")
        return True


def run_paced(
    runner: Runner,
    speed: int,
    clock: Callable[[], float] = time.perf_counter,
    sleep: Callable[[float], None] = time.sleep,
    max_ticks: int | None = None,
) -> None:
    """Tick at ``speed`` generations per second until interrupted.

    A late generation moves the deadline to now instead of skipping a period
    (L-006). ``max_ticks`` bounds the loop in tests.
    """
    period = 1.0 / speed
    deadline = clock()
    ticks = 0
    while max_ticks is None or ticks < max_ticks:
        ticks += 1
        if not runner.tick():
            sleep(HOLD_POLL_SECONDS)
            continue
        deadline += period
        delay = deadline - clock()
        if delay > 0:
            sleep(delay)
        else:
            deadline = clock()


def _request_exit(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    add_arguments(app.parser)
    args = app.process_args()

    if args.list_patterns:
        for entry in build_index():
            print(f"{entry.id}  ({entry.width}x{entry.height}, {entry.rule or 'B3/S23'})")
        return 0

    # Validate everything the panel doesn't decide before taking the matrix.
    try:
        if args.rule:
            parse_rule(args.rule)
        if args.pattern:
            load_pattern(args.pattern)
    except ValueError as exc:
        app.parser.error(str(exc))

    # Opened before the matrix drops root, so the descriptor stays writable.
    timing_stream = open(args.timing_out, "w", encoding="utf-8") if args.timing_out else None

    if not app.initialize_matrix():
        if timing_stream is not None:
            timing_stream.close()
        app.parser.print_help()
        return 1
    height, width = app.height, app.width
    try:
        plan = resolve_start(args, height, width)
    except ValueError as exc:
        app.parser.error(str(exc))

    print(
        f"Cellular automata: {plan.rule.notation}, {plan.source}, "
        f"{args.speed} generations/s, {width}x{height}"
    )
    for note in plan.notes:
        print(f"Note: {note}")

    engine = LifeEngine(plan.rule, plan.board)
    recorder = TimingRecorder(timing_stream) if timing_stream is not None else None
    runner = Runner(engine, app.canvas, app.matrix.SwapOnVSync, recorder)

    previous_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _request_exit)
    try:
        runner.show_current()
        run_paced(runner, args.speed)
    except KeyboardInterrupt:
        pass
    finally:
        # A second signal while the timing JSON is written would truncate it.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if recorder is not None:
            summary = recorder.finish(
                {
                    "program": "cellular_automata",
                    "rule": plan.rule.notation,
                    "source": plan.source,
                    "seed": plan.seed,
                    "density": args.density,
                    "speed": args.speed,
                    "width": width,
                    "height": height,
                    "history_capacity": engine.history.capacity,
                    "final_generation": engine.generation,
                    "held": runner.held,
                    "python": platform.python_version(),
                    "numpy": np.__version__,
                }
            )
            timing_stream.close()
            print(f"Timing: {summary['generations']} generations, total_ms {summary['total_ms']}")
        signal.signal(signal.SIGTERM, previous_sigterm)
        signal.signal(signal.SIGINT, signal.default_int_handler)
    print(f"Stopped at generation {engine.generation}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
