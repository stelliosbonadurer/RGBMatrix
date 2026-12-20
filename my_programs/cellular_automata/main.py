#!/usr/bin/env python3
"""Run a cellular automaton on the panel from random, a library pattern, a Wireworld
starter circuit, one cell (the 1-D rules), or a saved pattern.

Life-like rules, Brian's Brain, and the cyclic automaton (M6, D-030 to D-034),
Wireworld from its starter circuits (M7, D-036 to D-038), and Langton's Ant and
turmites from a turn rule such as RL or LLRR (M8, D-041 to D-044), and the 1-D
elementary rules 0-255 as a scrolling waterfall, newest row at the bottom (M9,
D-047 to D-049).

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
from cellular_automata.cycles import CycleWatch, next_seed
from cellular_automata.engine import Engine
from cellular_automata.live import LiveControl, start_listener
from cellular_automata.library import (
    build_index,
    centered_ants,
    load_pattern,
    one_cell_row,
    place_centered,
    place_row,
    random_ants,
    random_board,
    random_row,
    random_states,
)
from cellular_automata.palettes import CUSTOM, palette_names, render_plan, resolve
from cellular_automata.render import draw_ants, draw_cells
from cellular_automata.rle import Pattern, parse_rle
from cellular_automata.rule_notation import BRIANS_BRAIN, CYCLIC, ELEMENTARY, LANGTONS_ANT, LIFE, WIREWORLD, check_start
from cellular_automata.rules import AntRule, BrainRule, CyclicRule, ElementaryRule, LifeRule, WireRule, parse_rule
from cellular_automata.starters import STARTERS
from cellular_automata.timing import TimingRecorder
from dsa_visualizations.native_matrix import NativeMatrixApp
from matrix_controller.definitions import application_parameters
from matrix_controller.runtime_transport import (
    PROGRAM_CONFIG_ENVIRONMENT,
    FrameBoundaryRuntimeBridge,
    RuntimeControlClient,
)
from network_watcher.background import FRAME_SECONDS as POPUP_FRAME_SECONDS, BackgroundWatch
from network_watcher.panel import draw as draw_popup, load_fonts, paint

# D-012's speed, density, and seed ranges live in the parameter specs.
DEFAULT_DENSITY = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "density"
)
PATTERN_DEFAULT = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "pattern"
)
PALETTE_DEFAULT = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "palette"
)
RULE_DEFAULT = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "rule"
)
START_DEFAULT = next(
    p.default for p in application_parameters("cellular_automata") if p.name == "start"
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


def default_palette(args: argparse.Namespace) -> None:
    """A direct run keeps the default palette for any automaton (D-033): it becomes
    the automaton's first. The registry refuses a mismatch for managed launches."""
    if args.palette == PALETTE_DEFAULT and args.palette not in palette_names(args.automaton):
        args.palette = palette_names(args.automaton)[0]


def default_start(args: argparse.Namespace) -> str | None:
    """A direct Wireworld run with the default random start runs the chosen starter
    circuit (D-037), as the palette falls back (D-033); the note to print, or None.
    The registry refuses a random Wireworld launch, so a managed one never gets here."""
    if args.automaton == WIREWORLD and args.start == START_DEFAULT == "random":
        args.start = "starter"
        return f"Wireworld has no random start; running the {args.starter} starter circuit"
    return None


def rule_text(args: argparse.Namespace) -> str | None:
    """The rule to parse, or None for the pattern's own rule (D-010, D-014)."""
    if args.rule == "pattern":
        return None
    if args.rule == "custom":
        return args.custom_rule
    return args.rule


Rule = LifeRule | BrainRule | CyclicRule | WireRule | AntRule | ElementaryRule
FixedRule = BrainRule | CyclicRule | WireRule | AntRule | ElementaryRule


@dataclass
class StartPlan:
    board: np.ndarray
    rule: Rule
    source: str
    seed: int | None = None
    notes: list[str] = field(default_factory=list)
    # Langton's ants as (x, y, heading) (D-042); empty for the other automata.
    ants: list[tuple[int, int, int]] = field(default_factory=list)


def fixed_rule(args: argparse.Namespace) -> FixedRule | None:
    """The rule of an automaton whose launch fields decide it (D-034); None for Life.

    ``ValueError`` for cyclic options the engine can't run or a bad turn rule.
    """
    if args.automaton == LIFE:
        return None
    if args.automaton == BRIANS_BRAIN:
        return BrainRule()
    if args.automaton == WIREWORLD:
        return WireRule()
    if args.automaton == LANGTONS_ANT:
        return AntRule(args.ant_rule)
    if args.automaton == ELEMENTARY:
        return ElementaryRule(args.elementary_rule)
    return CyclicRule(args.cyclic_colors, args.cyclic_threshold, args.cyclic_neighborhood)


def _start_pattern(
    args: argparse.Namespace, environ: Mapping[str, str], states: int = 2
) -> tuple[Pattern, str]:
    """The library, starter, or saved pattern this launch starts from, and its label.

    The library holds Life patterns only (D-034) and the starter circuits are
    Wireworld's (D-037): ``check_start``. A saved pattern using a state the run
    doesn't have is refused, never wrapped.
    """
    check_start(args.automaton, args.start)
    if args.start == "library":
        return load_pattern(args.pattern), f"pattern {args.pattern}"
    if args.start == "starter":
        label = f"starter circuit {args.starter}"
        return parse_rle(STARTERS[args.starter], label, max_state=states - 1), label
    document = load_document(environ.get(PROGRAM_CONFIG_ENVIRONMENT))
    saved = find_pattern(document, args.automaton, args.saved_pattern)
    label = f"saved pattern {args.saved_pattern!r}"
    pattern = parse_rle(saved["rle"], label, max_state=states - 1)
    return pattern, label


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
    check_start(args.automaton, args.start)
    fixed = fixed_rule(args)
    if fixed is not None:
        return _resolve_fixed(args, fixed, height, width, environ)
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


def _resolve_fixed(
    args: argparse.Namespace,
    rule: FixedRule,
    height: int,
    width: int,
    environ: Mapping[str, str],
) -> StartPlan:
    """Brian's Brain, cyclic, Wireworld, Langton's Ant, or an elementary rule: the
    launch fields give the rule (D-034).

    ``resolve_start`` has already refused a start the automaton has no board for.
    """
    notes = []
    if args.rule != RULE_DEFAULT:
        notes.append(f"--rule {args.rule} is for Life-like rules and is ignored")
    ant = args.automaton == LANGTONS_ANT
    elementary = args.automaton == ELEMENTARY
    if args.start in ("saved", "starter"):
        pattern, label = _start_pattern(args, environ, rule.states)
        ants = centered_ants(pattern.ants, pattern.height, pattern.width, height, width) if ant else []
        # A 1-D pattern is the newest row, the bottom one (D-048, D-049).
        board = (place_row if elementary else place_centered)(pattern.cells, height, width)
        return StartPlan(board, rule, label, notes=notes, ants=ants)
    if args.start == "one-cell":
        return StartPlan(one_cell_row(height, width), rule, "one cell", notes=notes)
    seed = args.seed if args.seed is not None else secrets.randbelow(2**32)
    if elementary:
        board = random_row(height, width, args.density, seed)
        return StartPlan(board, rule, f"random row {args.density}%, seed {seed}", seed=seed, notes=notes)
    if ant:
        # An empty board; ant 1 in the middle facing up, the others by seed (D-043).
        ants = random_ants(args.ant_count, height, width, seed)
        board = np.zeros((height, width), dtype=np.uint8)
        source = f"{args.ant_count} ant{'s' if args.ant_count > 1 else ''}, seed {seed}"
        return StartPlan(board, rule, source, seed=seed, notes=notes, ants=ants)
    if args.automaton == BRIANS_BRAIN:
        board = random_board(height, width, args.density, seed)
        source = f"random {args.density}% firing, seed {seed}"
    else:
        board = random_states(height, width, rule.states, seed)
        source = f"random {rule.states} colors, seed {seed}"
    return StartPlan(board, rule, source, seed=seed, notes=notes)


# A random start's next board for a seed: (board, ants, label).
Reseed = Callable[[int], tuple[np.ndarray, list[tuple[int, int, int]], str]]


def random_reseed(args: argparse.Namespace, height: int, width: int) -> Reseed:
    """The random start's board for another seed, every other launch value kept."""

    def reseed(seed: int) -> tuple[np.ndarray, list[tuple[int, int, int]], str]:
        plan = resolve_start(argparse.Namespace(**{**vars(args), "seed": seed}), height, width)
        return plan.board, plan.ants, plan.source

    return reseed


def restart_reseed(args: argparse.Namespace, height: int, width: int) -> Reseed | None:
    """The reseed for a run that restarts when it loops or empties: a random start,
    except the cyclic automaton, whose finished spirals are themselves a loop."""
    if args.start != "random" or args.automaton == CYCLIC:
        return None
    return random_reseed(args, height, width)


class Runner:
    """Steps, draws, and swaps one generation per ``tick``; holds on a still board.

    ``held`` means paused. A still board holds with reason ``still`` (D-004,
    D-007); a managed run can also pause, play, and step (M3, D-018, D-019).

    A random start (``reseed`` and ``seed`` given) instead restarts while playing
    when its board loops (``cycles.REPEATS`` times) or empties: the next seed comes
    from the first (``cycles.next_seed``), and the old run stays in history.
    """

    def __init__(
        self,
        engine: Engine,
        canvas: Any,
        swap: Callable[[Any], Any],
        recorder: TimingRecorder | None = None,
        clock: Callable[[], float] = time.perf_counter,
        log: Callable[[str], None] = print,
        palette: str = "white",
        age_mode: bool = False,
        custom: Mapping[str, str] | None = None,
        reseed: Reseed | None = None,
        seed: int | None = None,
        overlay: Callable[[Any], None] | None = None,
    ) -> None:
        self.engine = engine
        self._overlay = overlay  # drawn over every board (network-watcher D-017)
        self._reseed = reseed if seed is not None else None
        self.first_seed = seed
        self.seed = seed
        self.restarts = 0
        self._watch = CycleWatch() if self._reseed is not None else None
        self._loop: int | None = None
        self._forget()
        self.canvas = canvas
        self._swap = swap
        self._recorder = recorder
        self._clock = clock
        self._log = log
        self.held = False
        self.reason: str | None = None
        self._covered = False  # a pop-up has the panel (network-watcher D-016)
        # The engine's rule decides the automaton and its states (D-030, D-035).
        self.states = engine.states
        self.automaton = engine.rule.automaton
        # The saved Custom palette (the config file), or None for the default.
        self.custom = dict(custom) if custom is not None else None
        self.palette = palette
        self.age_mode = bool(age_mode)
        self._background = (0, 0, 0)
        self._ant_color: tuple[int, int, int] | None = None
        self._table: list = []
        self._use_ages = False
        self._apply_palette(palette, self.age_mode, None)

    def _apply_palette(self, name: str, age_mode: bool, custom: Mapping[str, str] | None) -> None:
        colors = resolve(self.automaton, name, custom if custom is not None else self.custom)
        if name == CUSTOM and custom is not None:
            self.custom = dict(custom)
        self.palette = name
        # Reported as set; an automaton without an age mode draws plain (D-032).
        self.age_mode = bool(age_mode)
        self._background, self._table, self._use_ages = render_plan(
            self.automaton, colors, self.age_mode, self.states
        )
        self._ant_color = colors.get("ant")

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
        values = self.engine.ages if self._use_ages else self.engine.board
        lit = draw_cells(self.canvas, values, self._table, self._background)
        if self._ant_color is not None:
            lit += draw_ants(self.canvas, self.engine.ants, self._ant_color)
        if self._overlay is not None:
            self._overlay(self.canvas)
        return lit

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
    def ants(self) -> list[tuple[int, int, int]]:
        return self.engine.ants

    @property
    def steps_back(self) -> int:
        return self.engine.history.steps_back_available

    def cover(self, draw: Callable[[Any], None]) -> None:
        """Show a pop-up's frame; the board stays put and undrawn until ``uncover``."""
        self._covered = True
        draw(self.canvas)
        self.canvas = self._swap(self.canvas)

    def uncover(self) -> None:
        if self._covered:
            self._covered = False
            self.show_current()

    def show_current(self) -> None:
        if self._covered:  # a step or edit from the page; shown after the pop-up
            return
        self._draw()
        self.canvas = self._swap(self.canvas)

    def tick(self) -> bool:
        """One generation; False (and nothing drawn) while held."""
        if self.held:
            return False
        if self._advance():
            if self._reseed is not None and not np.any(self.engine.board):
                self._restart(f"Empty board at generation {self.engine.generation}")
                return True
            self.held = True
            self.reason = "still"
            live = int(np.count_nonzero(self.engine.board))
            state = "empty" if live == 0 else f"{live} live cells"
            self._log(f"Still board at generation {self.engine.generation} ({state}); holding it.")
        elif self._loop is not None:
            self._restart(
                f"Loop of {self._loop} generations repeated at generation {self.engine.generation}"
            )
        return True

    def _restart(self, why: str) -> None:
        """A fresh random board with the next seed, shown at once."""
        self.restarts += 1
        self.seed = next_seed(self.first_seed, self.restarts)
        board, ants, label = self._reseed(self.seed)
        self.engine.restart(board, ants)
        self._forget()
        self._log(f"{why}; restarting: {label}.")
        self.show_current()

    def _forget(self) -> None:
        """Watch afresh from the present board; what it saw no longer leads here."""
        self._loop = None
        if self._watch is not None:
            self._watch.reset()
            self._notice()

    def _notice(self) -> None:
        history = self.engine.history
        count = history.current_ant_count
        self._loop = self._watch.notice(history.current, history.current_ants[:count] if count else None)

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
        self._forget()
        self.reason = "user"
        self.show_current()
        return True

    def edit(self, board: np.ndarray, ants: list[tuple[int, int, int]] | None = None) -> None:
        """Make an edited board (and Langton's ants, D-042) the present while held,
        and show it (D-023)."""
        if self.engine.edit(board, ants):
            self._forget()
            self.reason = "user"
            self.show_current()

    def _advance(self) -> bool:
        """Step, draw, and swap one generation; True on a still board."""
        clock = self._clock
        started = clock()
        still = self.engine.step()
        if self._watch is not None:
            self._notice()
        stepped = clock()
        live = 0 if self._covered else self._draw()
        drawn = clock()
        if not self._covered:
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
    popup: Callable[[], Callable[[Any], None] | None] | None = None,
) -> None:
    """Tick at ``speed`` generations per second until interrupted.

    A late generation moves the deadline to now instead of skipping a period
    (L-006). ``max_ticks`` bounds the loop in tests.

    ``serve`` (a managed run) applies pending runtime operations. It runs before
    each tick and after every slice of at most ``SERVE_SLICE_SECONDS`` of waiting,
    so a request is answered within the supervisor's timeout at any speed
    (D-020). Leaving a hold restarts the period, so playing never bursts.

    While ``popup`` returns something to draw, it has the panel and no generation
    passes (network-watcher D-016).
    """
    period = 1.0 / speed
    deadline = clock()
    ticks = 0
    while max_ticks is None or ticks < max_ticks:
        ticks += 1
        if serve is not None:
            serve()
        if popup is not None:
            draw = popup()
            if draw is not None:
                runner.cover(draw)
                sleep(POPUP_FRAME_SECONDS)
                deadline = clock()
                continue
            runner.uncover()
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
    # The supervisor can signal twice; a second one must not cut the cleanup short.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def main() -> int:
    app = NativeMatrixApp()
    add_arguments(app.parser)
    args = app.process_args()

    if args.list_patterns:
        for entry in build_index():
            print(f"{entry.id}  ({entry.width}x{entry.height}, {entry.rule or 'B3/S23'})")
        return 0

    default_palette(args)
    start_note = default_start(args)

    # Validate everything the panel doesn't decide before taking the matrix.
    try:
        check_start(args.automaton, args.start)
        fixed = fixed_rule(args)
        chosen = rule_text(args)
        if chosen is not None and fixed is None:
            parse_rule(chosen)
        if args.start in ("library", "saved", "starter"):
            _start_pattern(args, os.environ, fixed.states if fixed is not None else 2)
        saved_custom = _saved_custom(args, os.environ)
        resolve(args.automaton, args.palette, saved_custom)
    except (OSError, ValueError) as exc:
        app.parser.error(str(exc))

    # Opened before the matrix drops root, so the descriptor stays writable.
    timing_stream = open(args.timing_out, "w", encoding="utf-8") if args.timing_out else None

    # Also before the drop: the device history and the fonts (network-watcher D-016).
    watch = fonts = None
    if args.scan_network:
        fonts = load_fonts()
        watch = BackgroundWatch(
            interval=args.scan_interval,
            popup_seconds=args.popup_seconds,
            forget_minutes=args.forget_minutes,
            time_zone=args.time_zone,
        )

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
        f"Cellular automata: {plan.rule.automaton} {plan.rule.notation}, {plan.source}, "
        f"{args.speed} generations/s, {args.palette}{' (age mode)' if args.age_mode else ''}, "
        f"{width}x{height}"
    )
    for note in ([start_note] if start_note else []) + plan.notes:
        print(f"Note: {note}")

    engine = Engine(plan.rule, plan.board, ants=plan.ants)
    recorder = TimingRecorder(timing_stream) if timing_stream is not None else None
    popup: Callable[[], Callable[[Any], None] | None] | None = None
    overlay: Callable[[Any], None] | None = None
    if watch is not None:
        import rgbmatrix.graphics as graphics

        def popup() -> Callable[[Any], None] | None:
            ops = watch.frame(width, height)
            return None if ops is None else lambda canvas: draw_popup(canvas, ops, fonts, graphics)

        def overlay(canvas: Any) -> None:
            paint(canvas, watch.badge(width, height), fonts, graphics)

    runner = Runner(
        engine,
        app.canvas,
        app.matrix.SwapOnVSync,
        recorder,
        palette=args.palette,
        age_mode=args.age_mode,
        custom=saved_custom,
        reseed=restart_reseed(args, height, width),
        seed=plan.seed,
        overlay=overlay,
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
        if watch is not None:
            watch.start()
        if runtime_client is not None and bridge is not None:
            listener = start_listener(runtime_client.serve, bridge.handle, stop_listener)
        run_paced(runner, args.speed, serve=serve, popup=popup)
    except KeyboardInterrupt:
        pass
    finally:
        stop_listener.set()
        if bridge is not None:
            bridge.close()
        if listener is not None:
            listener.join(timeout=1.0)
        if watch is not None:
            watch.stop()
        # A second signal while the timing JSON is written would truncate it.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if recorder is not None:
            summary = recorder.finish(
                {
                    "program": "cellular_automata",
                    "automaton": plan.rule.automaton,
                    "rule": plan.rule.notation,
                    "source": plan.source,
                    "seed": plan.seed,
                    "restarts": runner.restarts,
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
