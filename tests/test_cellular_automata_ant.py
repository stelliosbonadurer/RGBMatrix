"""Cellular automata M8: Langton's Ant and turmites (D-041 to D-046).

C1 to C6 of the langtons-ant plan. The page side is
tests/js/cellular_automata_ant.test.mjs; the JS copies of the palettes, states,
ant constants, and RLE ants are pinned by tests/test_web_pages.py.
"""

from __future__ import annotations

import json
import tracemalloc
import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import AUTOMATON_STATES, validate_document
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.frame_codec import decode_ants
from my_programs.cellular_automata.library import random_ants, random_states
from my_programs.cellular_automata.live import LiveControl
from my_programs.cellular_automata.palettes import (
    ANT_ROLES,
    AUTOMATON_ROLES,
    BUILTIN,
    ant_colors,
    palette_names,
    render_plan,
    resolve,
    state_colors,
)
from my_programs.cellular_automata.rle import parse_rle
from my_programs.cellular_automata.rule_notation import (
    ANT_TURNS,
    LANGTONS_ANT,
    MAX_ANTS,
    check_ant_rule,
    check_start,
)
from my_programs.cellular_automata.rules import AntRule
from matrix_controller.definitions import CELLULAR_AUTOMATA_MAX_ANTS
from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import RuntimeControlError
from matrix_controller.schema import ValidationError
from tests.test_cellular_automata_automata import make_runner
from tests.test_cellular_automata_live import action
from tests.test_cellular_automata_main import parse

SIZE = 64
UP, RIGHT, DOWN, LEFT = 0, 1, 2, 3
# Langton's highway: every 104 moves the ant is 2 cells further on a diagonal
# (left and down for the classic start facing up).
HIGHWAY_PERIOD = 104
HIGHWAY_STEP = (-2, 2)


def reference_ants(cells: dict, ants: list, turns: str, size: int | None):
    """One generation by the definition, on a dict board; ``size`` None is unbounded.

    Each ant in order: turn by its cell's letter, advance the cell's color, step.
    """
    colors = len(turns)
    moved = []
    for x, y, heading in ants:
        color = cells.get((x, y), 0)
        heading = (heading + {"R": 1, "L": -1, "N": 0, "U": 2}[turns[color]]) % 4
        cells[(x, y)] = (color + 1) % colors
        x += (0, 1, 0, -1)[heading]
        y += (-1, 0, 1, 0)[heading]
        if size is not None:
            x, y = x % size, y % size
        moved.append((x, y, heading))
    return moved


def dict_of(board: np.ndarray) -> dict:
    rows, cols = np.nonzero(board)
    return {(int(x), int(y)): int(board[y, x]) for y, x in zip(rows, cols)}


def board_of(cells: dict, size: int) -> np.ndarray:
    board = np.zeros((size, size), dtype=np.uint8)
    for (x, y), color in cells.items():
        board[y, x] = color
    return board


def trajectory(size: int, moves: int, capacity: int = 2) -> list:
    """The classic ant's (x, y, heading) after 0..``moves`` moves on a ``size`` board."""
    engine = Engine(AntRule("RL"), np.zeros((size, size), dtype=np.uint8), capacity, ants=[(size // 2, size // 2, UP)])
    path = [engine.ants[0]]
    for _ in range(moves):
        engine.step()
        path.append(engine.ants[0])
    return path


def highway_runs(path: list, size: int, minimum: int) -> list[tuple[int, int]]:
    """(first, last) moves of each stretch of at least ``minimum`` moves where the ant
    repeats the highway's 104-move step (wrapping on a ``size`` torus)."""
    step = (HIGHWAY_STEP[0] % size, HIGHWAY_STEP[1] % size)

    def on_highway(t: int) -> bool:
        a, b = path[t], path[t + HIGHWAY_PERIOD]
        return ((b[0] - a[0]) % size, (b[1] - a[1]) % size) == step and a[2] == b[2]

    runs, start = [], None
    for t in range(len(path) - HIGHWAY_PERIOD):
        if on_highway(t):
            start = t if start is None else start
        else:
            if start is not None and t - start >= minimum:
                runs.append((start, t + HIGHWAY_PERIOD - 1))
            start = None
    if start is not None and len(path) - HIGHWAY_PERIOD - start >= minimum:
        runs.append((start, len(path) - 1))
    return runs


class PixelCanvas:
    """A canvas that keeps each lit pixel's last color."""

    def __init__(self) -> None:
        self.pixels: dict[tuple[int, int], tuple[int, int, int]] = {}

    def Clear(self) -> None:
        self.pixels.clear()

    def Fill(self, red: int, green: int, blue: int) -> None:
        self.pixels.clear()

    def SetPixel(self, x: int, y: int, red: int, green: int, blue: int) -> None:
        self.pixels[(x, y)] = (red, green, blue)


def frame_rows(board: np.ndarray) -> list[str]:
    digits = "".join(format(int(v), "x") for v in board.ravel())
    return [digits[i : i + 128] for i in range(0, len(digits), 128)]


class AntRuleTests(unittest.TestCase):
    """C1 (D-041)."""

    def test_turn_rules(self) -> None:
        self.assertEqual(check_ant_rule(" llrr "), "LLRR")
        self.assertEqual(check_ant_rule("R" * 16), "R" * 16)
        for bad in ("", "R", "R" * 17, "RX", "R L", "-RL", 12):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_ant_rule(bad)  # type: ignore[arg-type]
        rule = AntRule("rlnu")
        self.assertEqual((rule.automaton, rule.states, rule.notation), (LANGTONS_ANT, 4, "RLNU"))
        self.assertEqual(rule.turn_steps(), (1, 3, 0, 2))
        self.assertEqual(rule.table().tolist(), [1, 2, 3, 0])
        self.assertEqual(set(ANT_TURNS), set("LRNU"))

    def test_matches_the_reference_on_the_torus(self) -> None:
        cases = (
            ("RL", [(32, 32, UP)], None),
            ("LLRR", [(10, 50, RIGHT)], None),
            ("RLNU", [(0, 0, LEFT), (63, 63, DOWN)], 3),
            ("LRRRRRLLR", random_ants(4, SIZE, SIZE, seed=7), 9),
        )
        for turns, ants, seed in cases:
            with self.subTest(turns=turns):
                board = (
                    np.zeros((SIZE, SIZE), dtype=np.uint8)
                    if seed is None
                    else random_states(SIZE, SIZE, len(turns), seed)
                )
                engine = Engine(AntRule(turns), board, ants=ants)
                cells, expected = dict_of(board), list(ants)
                for generation in range(600):
                    engine.step()
                    expected = reference_ants(cells, expected, turns, SIZE)
                    self.assertEqual(engine.ants, expected, generation)
                np.testing.assert_array_equal(engine.board, board_of(cells, SIZE))

    def test_two_ants_on_one_cell_move_in_order(self) -> None:
        engine = Engine(AntRule("RL"), np.zeros((8, 8), dtype=np.uint8), ants=[(4, 4, UP), (4, 4, UP)])
        still = engine.step()
        # The first turns right on color 0 and leaves it 1; the second turns left on 1
        # and leaves it 0 again.
        self.assertEqual(engine.ants, [(5, 4, RIGHT), (3, 4, LEFT)])
        self.assertEqual(int(np.count_nonzero(engine.board)), 0)
        # The board is unchanged but the ants moved: not still.
        self.assertFalse(still)


class HighwayTests(unittest.TestCase):
    """C2: the classic ant's highway, unwrapped and on the 64x64 torus."""

    @classmethod
    def setUpClass(cls) -> None:
        # 400 cells leave room for the chaos and 2,000 moves of highway unwrapped.
        cls.unwrapped = trajectory(400, 12_000)

    def test_matches_the_reference_on_an_unwrapped_board(self) -> None:
        cells, ants = {}, [(200, 200, UP)]
        for move in range(1, 12_001):
            ants = reference_ants(cells, ants, "RL", None)
            if move % 1000 == 0:
                self.assertEqual(self.unwrapped[move], ants[0], move)

    def test_the_highway_starts_at_move_9977(self) -> None:
        runs = highway_runs(self.unwrapped, 400, 1000)
        self.assertEqual(runs, [(9977, 12_000)])
        # Before it, the chaos stays inside 45x49 cells: it fits the 64x64 panel.
        xs = [x for x, _y, _h in self.unwrapped[:9977]]
        ys = [y for _x, y, _h in self.unwrapped[:9977]]
        self.assertEqual((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), (49, 45))

    def test_on_the_64x64_torus_the_highway_forms_then_runs_into_its_own_wake(self) -> None:
        torus = trajectory(SIZE, 100_000, capacity=1000)
        shift = 200 - SIZE // 2
        same = [
            ((x - shift) % SIZE, (y - shift) % SIZE, h) == torus[t]
            for t, (x, y, h) in enumerate(self.unwrapped)
        ]
        # Identical to the unwrapped ant until move 10,970, highway included: it forms.
        self.assertEqual(same.index(False), 10_970)
        # About 1,000 moves (about 19 cells) of highway, then it wraps into the chaos
        # it left and no highway forms again in 100,000 moves (400,000 measured, log).
        self.assertEqual(highway_runs(torus, SIZE, 200), [(9977, 10_969)])


class HotPathTests(unittest.TestCase):
    """C3: an ant step allocates under 2 KB."""

    def test_steps_allocate_no_arrays(self) -> None:
        for turns, ants in (("RL", [(32, 32, UP)]), ("LLRR", random_ants(MAX_ANTS, SIZE, SIZE, seed=3))):
            engine = Engine(AntRule(turns), np.zeros((SIZE, SIZE), dtype=np.uint8), ants=ants)
            engine.step()
            tracemalloc.start()
            try:
                base = tracemalloc.get_traced_memory()[0]
                for _ in range(10):
                    engine.step()
                peak = tracemalloc.get_traced_memory()[1] - base
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 2048, turns)


class HistoryAndEditTests(unittest.TestCase):
    """C4 (D-042)."""

    def test_step_back_restores_ant_positions_and_headings(self) -> None:
        engine = Engine(AntRule("LLRR"), np.zeros((SIZE, SIZE), dtype=np.uint8), ants=random_ants(3, SIZE, SIZE, 5))
        seen = [(engine.board.copy(), engine.ants)]
        for _ in range(60):
            engine.step()
            seen.append((engine.board.copy(), engine.ants))
        for back in range(1, 40):
            self.assertTrue(engine.step_back())
            board, ants = seen[-1 - back]
            self.assertEqual(engine.ants, ants, back)
            np.testing.assert_array_equal(engine.board, board)
        for forward in range(39):
            self.assertFalse(engine.step())
            board, ants = seen[-39 + forward]
            self.assertEqual(engine.ants, ants)
            np.testing.assert_array_equal(engine.board, board)

    def test_history_wraps_and_cuts_with_several_ants(self) -> None:
        # M8 review finding 2: a capacity-3 ring, stepping on after a step back, and
        # an edit after a step back.
        engine = Engine(AntRule("RL"), np.zeros((SIZE, SIZE), dtype=np.uint8), 3, ants=[(5, 5, UP), (40, 40, LEFT)])
        cells, ants, seen = {}, [(5, 5, UP), (40, 40, LEFT)], []
        for _ in range(7):
            engine.step()
            ants = reference_ants(cells, ants, "RL", SIZE)
            seen.append(ants)
        self.assertEqual(engine.ants, seen[-1])
        self.assertTrue(engine.step_back())
        self.assertTrue(engine.step_back())
        self.assertFalse(engine.step_back())
        self.assertEqual(engine.ants, seen[-3])
        # A new step after the edit drops the later entries and starts from the edit.
        engine.edit(engine.board.copy(), [(10, 10, RIGHT)])
        self.assertEqual(engine.history.steps_back_available, 1)
        engine.step()
        self.assertEqual(engine.ants, [(10, 11, DOWN)])
        self.assertTrue(engine.step_back())
        self.assertEqual(engine.ants, [(10, 10, RIGHT)])
        self.assertTrue(engine.step_back())
        self.assertEqual(engine.ants, seen[-3])

    def test_a_board_without_ants_is_still(self) -> None:
        board = random_states(SIZE, SIZE, 4, seed=1)
        engine = Engine(AntRule("LLRR"), board)
        self.assertTrue(engine.step())
        np.testing.assert_array_equal(engine.board, board)

    def test_set_frame_places_turns_and_removes_ants(self) -> None:
        runner = make_runner("--automaton", "langtons-ant", "--palette", "mono", "--ant-count", "2", "--seed", "4")
        live = LiveControl(runner, run_id="7")
        for _ in range(30):
            runner.tick()
        live.apply("command", action("pause"))
        frame = live.apply("command", action("get_frame"))["frame"]
        self.assertEqual(frame["ants"], [list(ant) for ant in runner.ants])
        board = runner.board.copy()
        before = runner.generation
        # Keep the board, remove the second ant, turn the first, add one.
        first = runner.ants[0]
        ants = [[first[0], first[1], (first[2] + 1) % 4], [5, 6, LEFT]]
        live.apply("command", action("set_frame", {"rows": frame["rows"], "ants": ants}))
        self.assertTrue(runner.edited)
        self.assertEqual(runner.generation, before)
        self.assertEqual(runner.ants, [tuple(ant) for ant in ants])
        np.testing.assert_array_equal(runner.board, board)
        # Rows without ants keep them.
        board[0, 0] = 1
        live.apply("command", action("set_frame", {"rows": frame_rows(board)}))
        self.assertEqual(runner.ants, [tuple(ant) for ant in ants])
        # Stepping on moves the edited ants; stepping back returns to the edit.
        expected = reference_ants(dict_of(runner.board), runner.ants, "RL", SIZE)
        live.apply("command", action("step_forward"))
        self.assertEqual(runner.ants, expected)
        self.assertTrue(live.apply("command", action("step_back"))["state"]["edited"])
        self.assertEqual(runner.ants, [tuple(ant) for ant in ants])

    def test_bad_ants_are_refused(self) -> None:
        runner = make_runner("--automaton", "langtons-ant", "--palette", "mono")
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        rows = live.apply("command", action("get_frame"))["frame"]["rows"]
        for ants, pattern in (
            ([[64, 0, 0]], "off the 64x64"),
            ([[0, 0, 4]], "heading 4"),
            ([[0, 0, True]], "whole numbers"),
            ([[0, 0]], "whole numbers"),
            ([[0, 0, 0]] * (MAX_ANTS + 1), "at most 16"),
            ("0,0,0", "at most 16"),
        ):
            with self.subTest(ants=ants), self.assertRaisesRegex(RuntimeControlError, pattern):
                live.apply("command", action("set_frame", {"rows": rows, "ants": ants}))
        self.assertEqual(runner.ants, [(32, 32, UP)])
        life = LiveControl(make_runner("--palette", "white"), run_id="7")
        life.apply("command", action("pause"))
        life_rows = life.apply("command", action("get_frame"))["frame"]["rows"]
        with self.assertRaisesRegex(RuntimeControlError, "only Langton's Ant"):
            life.apply("command", action("set_frame", {"rows": life_rows, "ants": []}))
        self.assertNotIn("ants", life.apply("command", action("get_frame"))["frame"])
        self.assertEqual(decode_ants([[1, 2, 3]], SIZE, SIZE), [(1, 2, 3)])

    def test_a_board_with_no_ants_pauses_and_an_ant_placed_runs(self) -> None:
        runner = make_runner("--automaton", "langtons-ant", "--palette", "mono")
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        rows = live.apply("command", action("get_frame"))["frame"]["rows"]
        live.apply("command", action("set_frame", {"rows": rows, "ants": []}))
        live.apply("command", action("play"))
        runner.tick()
        self.assertEqual((runner.held, runner.reason), (True, "still"))
        live.apply("command", action("set_frame", {"rows": rows, "ants": [[10, 10, RIGHT]]}))
        live.apply("command", action("play"))
        runner.tick()
        self.assertFalse(runner.held)
        self.assertEqual(runner.ants, [(10, 11, DOWN)])


class LaunchTests(unittest.TestCase):
    """C5 (D-043, D-044)."""

    def _argv(self, values: dict):
        definition = build_default_registry().get("cellular_automata")
        definition.validate_parameters(values)
        matrix = {parameter.name: parameter.default for parameter in definition.matrix_parameters}
        argv = definition.build_argv("/fixed/python", values, matrix_values=matrix)
        app = ca_main.NativeMatrixApp()
        ca_main.add_arguments(app.parser)
        return app.parser.parse_args(argv[2:])

    def test_the_random_start_round_trips(self) -> None:
        args = self._argv({"automaton": "langtons-ant", "ant_rule": "llrr", "ant_count": 3, "seed": 9, "palette": "heat"})
        plan = ca_main.resolve_start(args, SIZE, SIZE)
        # main imports the package as ``cellular_automata``: compare notations.
        self.assertEqual((plan.rule.notation, plan.rule.states), ("LLRR", 4))
        self.assertEqual(int(np.count_nonzero(plan.board)), 0)
        self.assertEqual(plan.ants, random_ants(3, SIZE, SIZE, 9))
        self.assertEqual(plan.ants[0], (32, 32, UP))
        self.assertEqual(ca_main.resolve_start(args, SIZE, SIZE).ants, plan.ants)
        self.assertEqual(plan.seed, 9)
        self.assertEqual(MAX_ANTS, CELLULAR_AUTOMATA_MAX_ANTS)

    def test_bad_rules_and_starts_are_refused(self) -> None:
        definition = build_default_registry().get("cellular_automata")
        for values, pattern in (
            ({"automaton": "langtons-ant", "palette": "mono", "ant_rule": "RX"}, "ant_rule.*invalid turn rule"),
            ({"palette": "white", "ant_rule": "-RL"}, "ant_rule"),
            ({"automaton": "langtons-ant", "palette": "mono", "start": "library"}, "start.*Life patterns"),
            ({"automaton": "langtons-ant", "palette": "mono", "start": "starter"}, "start.*Wireworld's"),
            ({"automaton": "langtons-ant", "palette": "white"}, "palette.*not a langtons-ant palette"),
            ({"automaton": "langtons-ant", "palette": "mono", "ant_count": 17}, "ant_count"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValidationError, pattern):
                definition.validate_parameters(values)
        for argv, pattern in (
            (("--automaton", "langtons-ant", "--ant-rule", "R"), "invalid turn rule"),
            (("--automaton", "langtons-ant", "--start", "library"), "Life patterns"),
        ):
            with self.subTest(argv=argv), self.assertRaisesRegex(ValueError, pattern):
                ca_main.resolve_start(parse(*argv), SIZE, SIZE)
        check_start(LANGTONS_ANT, "random")
        check_start(LANGTONS_ANT, "saved")

    def test_a_saved_pattern_brings_its_ants(self) -> None:
        rle = "#ant 0 0 E\n#ant 3 2 W\nx = 4, y = 3, rule = LLRR\nA2.C$$3.B!"
        document = {"patterns": [{"name": "two", "automaton": "langtons-ant", "rle": rle}]}
        validate_document(document)
        self.assertEqual(parse_rle(rle, max_state=3).ants, ((0, 0, RIGHT), (3, 2, LEFT)))
        config = {"RGB_MATRIX_PROGRAM_CONFIG": json.dumps(document)}
        args = parse("--automaton", "langtons-ant", "--ant-rule", "LLRR", "--start", "saved", "--saved-pattern", "two")
        plan = ca_main.resolve_start(args, SIZE, SIZE, environ=config)
        top, left = (SIZE - 3) // 2, (SIZE - 4) // 2
        self.assertEqual(plan.ants, [(left, top, RIGHT), (left + 3, top + 2, LEFT)])
        self.assertEqual((int(plan.board[top, left]), int(plan.board[top + 2, left + 3])), (1, 2))
        # Colors past the rule's are refused at launch, never wrapped.
        with self.assertRaisesRegex(ValueError, "state 3"):
            ca_main.resolve_start(parse(*args_with(args, "--ant-rule", "RLR")), SIZE, SIZE, environ=config)
        self.assertEqual(AUTOMATON_STATES[LANGTONS_ANT], 16)

    def test_bad_ant_lines_are_refused(self) -> None:
        for rle, pattern in (
            ("#ant 4 0 N\nx = 4, y = 1\n4.!", "outside the declared 4x1"),
            ("#ant 0 0 X\nx = 1, y = 1\n.!", "#ant <x> <y>"),
            ("#ant -1 0 N\nx = 1, y = 1\n.!", "#ant <x> <y>"),
            ("".join("#ant 0 0 N\n" for _ in range(MAX_ANTS + 1)) + "x = 1, y = 1\n.!", "at most 16"),
        ):
            with self.subTest(rle=rle[:20]), self.assertRaisesRegex(ValueError, pattern):
                validate_document({"patterns": [{"name": "x", "automaton": "langtons-ant", "rle": rle}]})
        # An ant on an empty board saves; '#antenna' is just a comment.
        validate_document({"patterns": [{"name": "x", "automaton": "langtons-ant", "rle": "#ant 0 0 N\nx = 1, y = 1\n!"}]})
        self.assertEqual(parse_rle("#antenna\nx = 1, y = 1\no!").ants, ())

    def test_an_ordinary_comment_starting_with_ant_is_not_an_ant(self) -> None:
        # M8 review finding 1: a Life pattern's "#ant farm" comment was refused.
        rle = "#ant farm by someone\nx = 1, y = 1\no!"
        validate_document({"patterns": [{"name": "x", "automaton": "life", "rle": rle}]})
        self.assertEqual(parse_rle(rle).ants, ())

    def test_random_ants_never_share_a_cell(self) -> None:
        # M8 review finding 4: seed 13466 put ant 2 on ant 1's cell.
        for seed in (13466, *range(50)):
            ants = random_ants(MAX_ANTS, SIZE, SIZE, seed)
            self.assertEqual(len({(x, y) for x, y, _h in ants}), MAX_ANTS, seed)
            self.assertEqual(ants[0], (32, 32, UP))
        self.assertEqual(random_ants(2, SIZE, SIZE, 13466)[0], (32, 32, UP))


def args_with(args, *extra: str) -> list[str]:
    """The saved-start argv of ``test_a_saved_pattern_brings_its_ants`` with ``extra``."""
    return ["--automaton", "langtons-ant", "--start", "saved", "--saved-pattern", args.saved_pattern, *extra]


class PaletteTests(unittest.TestCase):
    """C6 (D-045)."""

    def test_builtins_and_custom_use_the_ant_roles(self) -> None:
        self.assertEqual(AUTOMATON_ROLES[LANGTONS_ANT], ANT_ROLES)
        self.assertEqual(palette_names(LANGTONS_ANT), ("mono", "heat", "aurora", "custom"))
        for colors in BUILTIN[LANGTONS_ANT].values():
            self.assertEqual(set(colors), set(ANT_ROLES))
        validate_document({"patterns": [], "palettes": {LANGTONS_ANT: BUILTIN[LANGTONS_ANT]["heat"]}})
        with self.assertRaisesRegex(ValueError, "first"):
            validate_document({"patterns": [], "palettes": {LANGTONS_ANT: BUILTIN["wireworld"]["classic"]}})

    def test_colors_run_from_first_to_last(self) -> None:
        mono = resolve(LANGTONS_ANT, "mono")
        self.assertEqual(state_colors(LANGTONS_ANT, mono, 2), [mono["dead"], mono["first"]])
        sixteen = ant_colors(mono, 16)
        self.assertEqual((len(sixteen), sixteen[0], sixteen[-1]), (15, mono["first"], mono["last"]))
        for age_mode in (False, True):
            background, table, ages = render_plan(LANGTONS_ANT, mono, age_mode, 4)
            self.assertEqual((background, ages), (mono["dead"], False))
            self.assertEqual(table, [None, *ant_colors(mono, 4)])

    def test_the_runner_draws_ants_over_their_cells_and_recolors_live(self) -> None:
        args = parse("--automaton", "langtons-ant", "--palette", "mono", "--ant-count", "3", "--seed", "2")
        plan = ca_main.resolve_start(args, SIZE, SIZE)
        canvas = PixelCanvas()
        runner = ca_main.Runner(
            Engine(plan.rule, plan.board, ants=plan.ants), canvas, lambda c: c, log=lambda _m: None, palette="mono"
        )
        for _ in range(20):
            runner.tick()
        mono = resolve(LANGTONS_ANT, "mono")
        ant_cells = {(x, y) for x, y, _h in runner.ants}
        for cell in ant_cells:
            self.assertEqual(canvas.pixels[cell], mono["ant"], cell)
        cells = {(int(x), int(y)) for y, x in zip(*np.nonzero(runner.board))}
        self.assertTrue(cells - ant_cells)
        for cell in cells - ant_cells:
            self.assertEqual(canvas.pixels[cell], mono["first"], cell)
        self.assertEqual(set(canvas.pixels), cells | ant_cells)
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        live.apply("command", action("set_palette", {"palette": "aurora", "age_mode": False}))
        aurora = resolve(LANGTONS_ANT, "aurora")
        for cell in ant_cells:
            self.assertEqual(canvas.pixels[cell], aurora["ant"], cell)

    def test_the_snapshot_names_the_ant(self) -> None:
        runner = make_runner("--automaton", "langtons-ant", "--ant-rule", "LRRRRRLLR", "--palette", "aurora")
        state = LiveControl(runner, run_id="1").snapshot()["state"]
        self.assertEqual((state["automaton"], state["states"], state["rule"]), (LANGTONS_ANT, 9, "LRRRRRLLR"))


if __name__ == "__main__":
    unittest.main()
