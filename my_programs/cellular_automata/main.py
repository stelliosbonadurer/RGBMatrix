#!/usr/bin/env python3
"""Run a Life-like automaton on the panel from random or a library pattern.

The plain M1 entry point: ``launch_rgbmatrix.py`` lists and starts it. A still board
(a generation equal to the one before) stops stepping and holds that frame, dark
when everything died (D-004, D-007). Launched by the controller, the run also takes
live controls from the program page: pause, play, and step (M3, ``live.py``).
"""

from __future__ import annotations

import argparse
import os
import platform
import secrets
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROGRAMS_ROOT = PROJECT_ROOT / "my_programs"
for import_root in (PROJECT_ROOT, PROGRAMS_ROOT):
    value = str(import_root)
    if value not in sys.path:
        sys.path.insert(0, value)

import numpy as np

from cellular_automata.config_file import custom_palette, find_pattern, load_document
from cellular_automata.engine import LifeEngine
from cellular_automata.live import LiveControl, start_listener
from cellular_automata.library import build_index, load_pattern, place_centered, random_board
from cellular_automata.palettes import CUSTOM, color_table, resolve
from cellular_automata.render import draw_cells, plain_table
from cellular_automata.rle import Pattern, parse_rle
from cellular_automata.rules import LifeRule, parse_rule
from cellular_automata.timing import TimingRecorder
from dsa_visualizations.native_matrix import NativeMatrixApp
from matrix_controller.definitions import application_parameters
from matrix_controller.runtime_transport import (
    PROGRAM_CONFIG_ENVIRONMENT,
    FrameBoundaryRuntimeBridge,
    RuntimeControlClient,
)

# D-012's speed, density, and seed ranges live in the parameter specs.
DEFAULT_DENSITY = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "density"
)
PATTERN_DEFAULT = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "pattern"
)
DEFAULT_RULE = "life"
HOLD_POLL_SECONDS = 0.1
# A managed run serves runtime operations at least this often (D-020).
SERVE_SLICE_SECONDS = 0.02
# Below the supervisor's 1 s request timeout, as FFT does.
BRIDGE_RESPONSE_SECONDS = 0.75


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """The managed program's options (one contract with the page), plus two CLI-only ones.

    Run directly, a missing ``--seed`` is chosen and printed (D-012), so its argparse
    default is None; the controller always passes one (D-013).
    """
    for parameter in application_parameters("cellular_automata"):
        if parameter.name == "seed":
            parameter.add_to_argparse(parser, argument_default=None)
        else:
            parameter.add_to_argparse(parser)
    parser.add_argument(
        "--list-patterns", action="store_true", help="Print the library pattern ids and exit."
    )
    parser.add_argument(
        "--timing-out",
        help="Write per-generation timing JSON here when the run ends (Pi measurement).",
    )


def rule_text(args: argparse.Namespace) -> str | None:
    """The rule to parse, or None for the pattern's own rule (D-010, D-014)."""
    if args.rule == "pattern":
        return None
    if args.rule == "custom":
        return args.custom_rule
    return args.rule


@dataclass
class StartPlan:
    board: np.ndarray
    rule: LifeRule
    source: str
    seed: int | None = None
    notes: list[str] = field(default_factory=list)


def _start_pattern(
    args: argparse.Namespace, environ: Mapping[str, str]
) -> tuple[Pattern, str]:
    """The library or saved pattern this launch starts from, and its label."""
    if args.start == "library":
        return load_pattern(args.pattern), f"pattern {args.pattern}"
    document = load_document(environ.get(PROGRAM_CONFIG_ENVIRONMENT))
    saved = find_pattern(document, args.automaton, args.saved_pattern)
    pattern = parse_rle(saved["rle"], f"saved pattern {args.saved_pattern!r}")
    return pattern, f"saved pattern {args.saved_pattern!r}"


def _saved_custom(args: argparse.Namespace, environ: Mapping[str, str]) -> Mapping[str, str] | None:
    """The saved Custom palette (D-028). The config is needed only for ``custom``;
    otherwise a file that can't be read just means the default Custom palette."""
    try:
        document = load_document(environ.get(PROGRAM_CONFIG_ENVIRONMENT))
    except (OSError, ValueError):
        if args.palette == CUSTOM:
            raise
        return None
    return custom_palette(document, args.automaton)


def resolve_start(
    args: argparse.Namespace,
    height: int,
    width: int,
    environ: Mapping[str, str] = os.environ,
) -> StartPlan:
    """The first board and the rule (D-010: the pattern's rule unless one is chosen).

    A saved pattern (D-024) comes from the config the supervisor passed in
    ``RGB_MATRIX_PROGRAM_CONFIG``, or the tracked default on a direct run.
    """
    chosen = rule_text(args)
    if args.start in ("library", "saved"):
        pattern, label = _start_pattern(args, environ)
        board = place_centered(pattern.cells, height, width)
        pattern_rule = parse_rule(pattern.rule or "B3/S23")
        plan = StartPlan(board, pattern_rule, label)
        if chosen is not None:
            plan.rule = parse_rule(chosen)
            if plan.rule != pattern_rule:
                plan.notes.append(
                    f"rule {plan.rule.notation} overrides the pattern's {pattern_rule.notation}"
                )
        return plan
    if args.pattern != PATTERN_DEFAULT:
        plan_notes = [f"--pattern {args.pattern} is ignored without --start library"]
    else:
        plan_notes = []
    seed = args.seed if args.seed is not None else secrets.randbelow(2**32)
    board = random_board(height, width, args.density, seed)
    rule = parse_rule(chosen or DEFAULT_RULE)
    return StartPlan(
        board, rule, f"random {args.density}% seed {seed}", seed=seed, notes=plan_notes
    )


class Runner:
    """Steps, draws, and swaps one generation per ``tick``; holds on a still board.

    ``held`` means paused. A still board holds with reason ``still`` (D-004,
    D-007); a managed run can also pause, play, and step (M3, D-018, D-019).
    """

    def __init__(
        self,
        engine: LifeEngine,
        canvas: Any,
        swap: Callable[[Any], Any],
        recorder: TimingRecorder | None = None,
        clock: Callable[[], float] = time.perf_counter,
        log: Callable[[str], None] = print,
        palette: str = "white",
        age_mode: bool = False,
        custom: Mapping[str, str] | None = None,
    ) -> None:
        self.engine = engine
        self.canvas = canvas
        self._swap = swap
        self._recorder = recorder
        self._clock = clock
        self._log = log
        self.held = False
        self.reason: str | None = None
        # Life-like rules have two states; M6-M9 automata bring their own count.
        self.states = 2
        self.automaton = "life"
        # The saved Custom palette (the config file), or None for the default.
        self.custom = dict(custom) if custom is not None else None
        self.palette = palette
        self.age_mode = bool(age_mode)
        self._background = (0, 0, 0)
        self._table: list = []
        self._apply_palette(palette, self.age_mode, None)

    def _apply_palette(self, name: str, age_mode: bool, custom: Mapping[str, str] | None) -> None:
        colors = resolve(self.automaton, name, custom if custom is not None else self.custom)
        if name == CUSTOM and custom is not None:
            self.custom = dict(custom)
        self.palette = name
        self.age_mode = bool(age_mode)
        self._background = colors["dead"]
        self._table = color_table(colors, True) if self.age_mode else plain_table(colors["alive"])

    def set_palette(
        self, name: str, age_mode: bool, custom: Mapping[str, str] | None = None
    ) -> None:
        """Change colors without a restart (D-009, D-028); ``ValueError`` if unknown.

        A held run is redrawn at once; a playing one shows it on the next tick.
        """
        self._apply_palette(name, age_mode, custom)
        if self.held:
            self.show_current()

    def _draw(self) -> int:
        values = self.engine.ages if self.age_mode else self.engine.board
        return draw_cells(self.canvas, values, self._table, self._background)

    @property
    def generation(self) -> int:
        return self.engine.generation

    @property
    def edited(self) -> bool:
        return self.engine.edited

    @property
    def board(self) -> np.ndarray:
        return self.engine.board

    @property
    def rule_notation(self) -> str:
        return self.engine.rule.notation

    @property
    def steps_back(self) -> int:
        return self.engine.history.steps_back_available

    def show_current(self) -> None:
        self._draw()
        self.canvas = self._swap(self.canvas)

    def tick(self) -> bool:
        """One generation; False (and nothing drawn) while held."""
        if self.held:
            return False
        if self._advance():
            self.held = True
            self.reason = "still"
            live = int(np.count_nonzero(self.engine.board))
            state = "empty" if live == 0 else f"{live} live cells"
            self._log(f"Still board at generation {self.engine.generation} ({state}); holding it.")
        return True

    def pause(self) -> None:
        if not self.held:
            self.held = True
            self.reason = "user"

    def play(self) -> None:
        self.held = False
        self.reason = None

    def step_forward(self) -> None:
        """One generation while held; a still result keeps reason ``still`` (D-019)."""
        self.reason = "still" if self._advance() else "user"

    def step_back(self) -> bool:
        """Show the previous generation while held; False at the oldest kept one."""
        if not self.engine.step_back():
            return False
        self.reason = "user"
        self.show_current()
        return True

    def edit(self, board: np.ndarray) -> None:
        """Make an edited board the present while held, and show it (D-023)."""
        if self.engine.edit(board):
            self.reason = "user"
            self.show_current()

    def _advance(self) -> bool:
        """Step, draw, and swap one generation; True on a still board."""
        clock = self._clock
        started = clock()
        still = self.engine.step()
        stepped = clock()
        live = self._draw()
        drawn = clock()
        self.canvas = self._swap(self.canvas)
        swapped = clock()
        if self._recorder is not None:
            self._recorder.record(started, stepped - started, drawn - stepped, swapped - drawn, live)
        return still


def run_paced(
    runner: Runner,
    speed: int,
    clock: Callable[[], float] = time.perf_counter,
    sleep: Callable[[float], None] = time.sleep,
    max_ticks: int | None = None,
    serve: Callable[[], Any] | None = None,
) -> None:
    """Tick at ``speed`` generations per second until interrupted.

    A late generation moves the deadline to now instead of skipping a period
    (L-006). ``max_ticks`` bounds the loop in tests.

    ``serve`` (a managed run) applies pending runtime operations. It runs before
    each tick and after every slice of at most ``SERVE_SLICE_SECONDS`` of waiting,
    so a request is answered within the supervisor's timeout at any speed
    (D-020). Leaving a hold restarts the period, so playing never bursts.
    """
    period = 1.0 / speed
    deadline = clock()
    ticks = 0
    while max_ticks is None or ticks < max_ticks:
        ticks += 1
        if serve is not None:
            serve()
        if not runner.tick():
            sleep(HOLD_POLL_SECONDS if serve is None else SERVE_SLICE_SECONDS)
            deadline = clock()
            continue
        deadline += period
        delay = deadline - clock()
        if delay <= 0:
            deadline = clock()
        elif serve is None:
            sleep(delay)
        else:
            while delay > 0:
                sleep(min(delay, SERVE_SLICE_SECONDS))
                serve()
                delay = deadline - clock()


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
        chosen = rule_text(args)
        if chosen is not None:
            parse_rule(chosen)
        if args.start in ("library", "saved"):
            _start_pattern(args, os.environ)
        saved_custom = _saved_custom(args, os.environ)
        resolve(args.automaton, args.palette, saved_custom)
    except (OSError, ValueError) as exc:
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
    except (OSError, ValueError) as exc:
        app.parser.error(str(exc))

    print(
        f"Cellular automata: {plan.rule.notation}, {plan.source}, "
        f"{args.speed} generations/s, {args.palette}{' (age mode)' if args.age_mode else ''}, "
        f"{width}x{height}"
    )
    for note in plan.notes:
        print(f"Note: {note}")

    engine = LifeEngine(plan.rule, plan.board)
    recorder = TimingRecorder(timing_stream) if timing_stream is not None else None
    runner = Runner(
        engine,
        app.canvas,
        app.matrix.SwapOnVSync,
        recorder,
        palette=args.palette,
        age_mode=args.age_mode,
        custom=saved_custom,
    )

    # A managed run gets live controls (M3); a direct run holds as before (A8).
    runtime_client = RuntimeControlClient.from_environment()
    bridge: FrameBoundaryRuntimeBridge | None = None
    serve: Callable[[], Any] | None = None
    stop_listener = threading.Event()
    listener: threading.Thread | None = None
    if runtime_client is not None:
        bridge = FrameBoundaryRuntimeBridge(max_pending=8, response_timeout=BRIDGE_RESPONSE_SECONDS)
        live = LiveControl(runner, run_id=os.environ.get("RGB_MATRIX_RUN_ID", "local"))
        serve = lambda: bridge.process_pending(live.apply, max_items=4)  # noqa: E731

    previous_sigterm = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _request_exit)
    try:
        runner.show_current()
        if runtime_client is not None and bridge is not None:
            listener = start_listener(runtime_client.serve, bridge.handle, stop_listener)
        run_paced(runner, args.speed, serve=serve)
    except KeyboardInterrupt:
        pass
    finally:
        stop_listener.set()
        if bridge is not None:
            bridge.close()
        if listener is not None:
            listener.join(timeout=1.0)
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
                    "palette": runner.palette,
                    "age_mode": runner.age_mode,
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
