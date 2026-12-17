"""Cellular automata M7: Wireworld with starter circuits (D-036 to D-040).

C1 to C6 of the wireworld plan. The page side is
tests/js/cellular_automata_wireworld.test.mjs; the JS copies of the palettes,
states, and notation are pinned by tests/test_web_pages.py.
"""

from __future__ import annotations

import json
import tracemalloc
import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import AUTOMATON_STATES, validate_document
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.library import place_centered, random_states
from my_programs.cellular_automata.live import LiveControl
from my_programs.cellular_automata.palettes import (
    AUTOMATON_ROLES,
    BUILTIN,
    WIRE_ROLES,
    palette_names,
    render_plan,
    resolve,
)
from my_programs.cellular_automata.rle import parse_rle
from my_programs.cellular_automata.rule_notation import (
    STARTER_NAMES,
    WIREWORLD,
    WIREWORLD_NOTATION,
    check_start,
)
from my_programs.cellular_automata.rules import WireRule
from my_programs.cellular_automata.starters import STARTERS
from matrix_controller.definitions import CELLULAR_AUTOMATA_STARTERS
from matrix_controller.registry import build_default_registry
from matrix_controller.schema import ValidationError
from tests.test_cellular_automata_automata import make_runner
from tests.test_cellular_automata_live import action
from tests.test_cellular_automata_main import parse

EMPTY, HEAD, TAIL, WIRE = 0, 1, 2, 3
SIZE = 64


def reference_wireworld(board: np.ndarray) -> np.ndarray:
    """One generation by the definition, with np.roll for the wrapping edges."""
    heads = (board == HEAD).astype(np.int64)
    count = sum(
        np.roll(heads, (dy, dx), axis=(0, 1))
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if (dy, dx) != (0, 0)
    )
    nxt = board.copy()
    nxt[board == HEAD] = TAIL
    nxt[board == TAIL] = WIRE
    nxt[(board == WIRE) & ((count == 1) | (count == 2))] = HEAD
    return nxt


def starter_cells(name: str) -> np.ndarray:
    return parse_rle(STARTERS[name], name, max_state=3).cells


def placed(cells: np.ndarray) -> tuple[np.ndarray, int, int]:
    """The board with ``cells`` centered, and the pattern's top-left corner on it."""
    height, width = cells.shape
    return place_centered(cells, SIZE, SIZE), (SIZE - height) // 2, (SIZE - width) // 2


def head_times(board: np.ndarray, cell: tuple[int, int], generations: int) -> list[int]:
    """The generations at which ``cell`` (pattern coordinates) holds an electron head."""
    full, top, left = placed(board)
    engine = Engine(WireRule(), full)
    row, column = cell[0] + top, cell[1] + left
    times = []
    for generation in range(1, generations + 1):
        engine.step()
        if engine.board[row, column] == HEAD:
            times.append(generation)
    return times


def without_electrons(cells: np.ndarray, rows: slice, columns: slice) -> np.ndarray:
    """A copy with the electrons in a region turned back into wire (an idle input)."""
    copy = cells.copy()
    region = copy[rows, columns]
    region[region > 0] = WIRE
    return copy


class WireRuleTests(unittest.TestCase):
    """C1 (D-036)."""

    def test_the_table_follows_the_definition(self) -> None:
        table = WireRule().table()
        for heads in range(9):
            self.assertEqual(table[EMPTY * 9 + heads], EMPTY)
            self.assertEqual(table[HEAD * 9 + heads], TAIL)
            self.assertEqual(table[TAIL * 9 + heads], WIRE)
            self.assertEqual(table[WIRE * 9 + heads], HEAD if heads in (1, 2) else WIRE, heads)
        self.assertEqual((WireRule.automaton, WireRule.states, WireRule.notation), (WIREWORLD, 4, "WireWorld"))

    def test_matches_the_definition_on_random_boards(self) -> None:
        for seed in range(4):
            board = random_states(SIZE, SIZE, 4, seed)
            engine = Engine(WireRule(), board)
            expected = board
            for _ in range(6):
                engine.step()
                expected = reference_wireworld(expected)
                np.testing.assert_array_equal(engine.board, expected, seed)

    def test_an_electron_runs_around_the_wrapping_edge(self) -> None:
        board = np.zeros((SIZE, SIZE), dtype=np.uint8)
        board[5, :] = WIRE
        board[5, 1], board[5, 0] = HEAD, TAIL  # moving right
        engine = Engine(WireRule(), board)
        for _ in range(SIZE):
            engine.step()
        # One lap of the 64-cell ring brings it back.
        np.testing.assert_array_equal(engine.board, board)

    def test_a_board_without_electrons_is_still(self) -> None:
        board = without_electrons(starter_cells("clock"), slice(None), slice(None))
        engine = Engine(WireRule(), placed(board)[0])
        self.assertTrue(engine.step())


class StarterTests(unittest.TestCase):
    """C2 (D-038): each starter's behavior."""

    def test_the_starters_are_the_launch_choices_and_fit(self) -> None:
        self.assertEqual(tuple(STARTERS), STARTER_NAMES)
        self.assertEqual(CELLULAR_AUTOMATA_STARTERS, STARTER_NAMES)
        for name in STARTERS:
            with self.subTest(name):
                cells = starter_cells(name)
                self.assertLessEqual(max(cells.shape), SIZE)
                self.assertEqual(int(cells.max()), WIRE)
                self.assertEqual(int(np.count_nonzero(cells == HEAD)), 2 if name == "or-gate" else 1)

    def test_the_clock_sends_an_electron_every_twelve_generations(self) -> None:
        times = head_times(starter_cells("clock"), (1, 44), 200)
        self.assertGreaterEqual(len(times), 10)
        self.assertEqual(set(np.diff(times).tolist()), {12})

    def test_the_diode_passes_electrons_one_way_only(self) -> None:
        cells = starter_cells("diode")
        # Top branch: past the forward diode (columns 24-25) to the far end.
        top = head_times(cells, (1, 44), 300)
        self.assertGreaterEqual(len(top), 15)
        self.assertEqual(set(np.diff(top).tolist()), {12})
        # Bottom branch: electrons reach the reversed diode, and nothing passes it.
        self.assertGreaterEqual(len(head_times(cells, (9, 20), 300)), 15)
        self.assertEqual(head_times(cells, (9, 30), 300), [])
        self.assertEqual(head_times(cells, (9, 44), 300), [])

    def test_each_diode_blocks_the_other_direction(self) -> None:
        # M7 review: fed from each end, the top (forward) diode passes only left to
        # right and the bottom (reversed) one only right to left.
        idle = without_electrons(starter_cells("diode"), slice(None), slice(None))

        def sent(row: int, head: int, tail: int, watch: int) -> list[int]:
            cells = idle.copy()
            cells[row, head], cells[row, tail] = HEAD, TAIL
            return head_times(cells, (row, watch), 60)

        for row, passes_right in ((1, True), (9, False)):
            with self.subTest(row=row):
                rightward = sent(row, 15, 14, 40)
                leftward = sent(row, 40, 41, 15)
                self.assertEqual(bool(rightward), passes_right, rightward)
                self.assertEqual(bool(leftward), not passes_right, leftward)

    def test_the_or_gate_outputs_either_input(self) -> None:
        cells = starter_cells("or-gate")
        output = (6, 44)
        only_a = head_times(without_electrons(cells, slice(10, 13), slice(0, 10)), output, 400)
        only_b = head_times(without_electrons(cells, slice(0, 3), slice(0, 7)), output, 400)
        both = head_times(cells, output, 400)
        self.assertEqual(set(np.diff(only_a).tolist()), {12})
        self.assertEqual(set(np.diff(only_b).tolist()), {18})
        # Coincident pulses merge into one; every other pulse passes.
        self.assertEqual(both, sorted(set(only_a) | set(only_b)))
        self.assertGreater(len(both), len(only_a))
        idle = without_electrons(cells, slice(None), slice(None))
        self.assertEqual(head_times(idle, output, 100), [])

    def test_or_gate_pulses_one_or_two_generations_apart_merge(self) -> None:
        # M7 review: the starter's clocks are in phase, so this junction claim needs
        # its own case. Moving B's electron along its loop shifts its pulses.
        cells = starter_cells("or-gate")
        output = (6, 44)
        only_a = head_times(without_electrons(cells, slice(10, 13), slice(0, 10)), output, 400)
        for shift in (1, 2):
            with self.subTest(shift=shift):
                shifted = cells.copy()
                head = int(np.flatnonzero(shifted[10] == HEAD)[0])
                shifted[10, head - 1 : head + 1] = WIRE
                shifted[10, head - 1 + shift], shifted[10, head + shift] = TAIL, HEAD
                only_b = head_times(without_electrons(shifted, slice(0, 3), slice(0, 7)), output, 400)
                both = head_times(shifted, output, 400)
                union = sorted(set(only_a) | set(only_b))
                close = [t for t in only_b if any(0 < abs(t - a) <= 2 for a in only_a)]
                self.assertTrue(close, "no pulses 1-2 generations apart")
                # Each close pair comes out as one pulse; nothing else is lost.
                self.assertEqual(len(both), len(union) - len(close))
                self.assertTrue(all(min(abs(t - u) for u in both) <= 2 for t in union))


class HotPathTests(unittest.TestCase):
    """C3: a Wireworld step allocates under 2 KB."""

    def test_steps_allocate_no_arrays(self) -> None:
        for board in (placed(starter_cells("or-gate"))[0], random_states(SIZE, SIZE, 4, seed=5)):
            engine = Engine(WireRule(), board)
            engine.step()
            tracemalloc.start()
            try:
                base = tracemalloc.get_traced_memory()[0]
                for _ in range(10):
                    engine.step()
                peak = tracemalloc.get_traced_memory()[1] - base
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 2048)


class HistoryAndEditTests(unittest.TestCase):
    """C4."""

    def test_step_back_and_forward_replay(self) -> None:
        engine = Engine(WireRule(), placed(starter_cells("diode"))[0])
        boards = [engine.board.copy()]
        for _ in range(15):
            engine.step()
            boards.append(engine.board.copy())
        for back in range(1, 8):
            self.assertTrue(engine.step_back())
            np.testing.assert_array_equal(engine.board, boards[-1 - back])
        for forward in range(7):
            engine.step()
            np.testing.assert_array_equal(engine.board, boards[-7 + forward])
        self.assertEqual(int(np.count_nonzero(engine.ages)), 0)

    def test_a_wire_branch_drawn_while_paused_carries_electrons(self) -> None:
        # The M7 Pi box's flow: run the clock starter, pause, draw a branch, play.
        runner = make_runner("--automaton", "wireworld", "--start", "starter", "--palette", "classic")
        live = LiveControl(runner, run_id="7")
        for _ in range(5):
            runner.tick()
        live.apply("command", action("pause"))
        frame = live.apply("command", action("get_frame"))["frame"]
        board = np.array([int(d, 16) for d in "".join(frame["rows"])], dtype=np.uint8).reshape(SIZE, SIZE)
        top, left = (SIZE - 3) // 2, (SIZE - 46) // 2
        # A branch down from the output wire at column 30, ten cells long.
        branch_column = left + 30
        board[top + 2 : top + 12, branch_column] = WIRE
        digits = "".join(format(int(v), "x") for v in board.ravel())
        rows = [digits[i : i + 128] for i in range(0, len(digits), 128)]
        live.apply("command", action("set_frame", {"rows": rows}))
        self.assertTrue(runner.edited)
        seen = set()
        for _ in range(40):
            live.apply("command", action("step_forward"))
            seen.update(np.nonzero(runner.board[:, branch_column] == HEAD)[0].tolist())
        self.assertTrue({top + 6, top + 11} <= seen, sorted(seen))

    def test_set_frame_refuses_state_four(self) -> None:
        runner = make_runner("--automaton", "wireworld", "--start", "starter", "--palette", "classic")
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        digits = "".join(live.apply("command", action("get_frame"))["frame"]["rows"])
        rows = ["4" + digits[1:128], *[digits[i : i + 128] for i in range(128, len(digits), 128)]]
        with self.assertRaisesRegex(Exception, "0-3"):
            live.apply("command", action("set_frame", {"rows": rows}))


class LaunchTests(unittest.TestCase):
    """C5 (D-037)."""

    def _argv(self, values: dict):
        definition = build_default_registry().get("cellular_automata")
        definition.validate_parameters(values)
        matrix = {parameter.name: parameter.default for parameter in definition.matrix_parameters}
        argv = definition.build_argv("/fixed/python", values, matrix_values=matrix)
        app = ca_main.NativeMatrixApp()
        ca_main.add_arguments(app.parser)
        return app.parser.parse_args(argv[2:])

    def test_each_starter_round_trips_and_runs_centered(self) -> None:
        for name in STARTER_NAMES:
            with self.subTest(name):
                args = self._argv({"automaton": "wireworld", "start": "starter", "starter": name, "palette": "copper"})
                plan = ca_main.resolve_start(args, SIZE, SIZE)
                # main imports the package as ``cellular_automata``: compare notations.
                self.assertEqual((plan.rule.notation, plan.rule.states), (WIREWORLD_NOTATION, 4))
                np.testing.assert_array_equal(plan.board, placed(starter_cells(name))[0])
                self.assertIn(name, plan.source)
                self.assertIsNone(plan.seed)

    def test_starts_each_automaton_has_no_board_for_are_refused(self) -> None:
        definition = build_default_registry().get("cellular_automata")
        refused = (
            ({"automaton": "wireworld", "palette": "classic"}, "start.*no random start"),
            ({"automaton": "wireworld", "palette": "classic", "start": "library"}, "start.*Life patterns.*starter"),
            ({"automaton": "life", "start": "starter"}, "start.*Wireworld's"),
            ({"automaton": "brians-brain", "palette": "electric", "start": "starter"}, "start.*Wireworld's"),
            ({"automaton": "wireworld", "start": "starter", "palette": "white"}, "palette.*not a wireworld palette"),
        )
        for values, pattern in refused:
            with self.subTest(values=values), self.assertRaisesRegex(ValidationError, pattern):
                definition.validate_parameters(values)
        definition.validate_parameters({"automaton": "wireworld", "start": "saved", "saved_pattern": "x", "palette": "custom"})
        for automaton, start in (("life", "random"), ("life", "library"), ("cyclic", "random"), ("wireworld", "starter")):
            check_start(automaton, start)

    def test_the_child_refuses_them_too(self) -> None:
        for argv, pattern in (
            (("--automaton", "wireworld", "--start", "random"), "no random start"),
            (("--automaton", "wireworld", "--start", "library"), "Life patterns"),
            (("--start", "starter"), "Wireworld's"),
            (("--automaton", "cyclic", "--start", "starter"), "Wireworld's"),
        ):
            with self.subTest(argv=argv), self.assertRaisesRegex(ValueError, pattern):
                ca_main.resolve_start(parse(*argv), SIZE, SIZE)

    def test_a_direct_run_with_the_default_start_runs_the_starter(self) -> None:
        args = parse("--automaton", "wireworld", "--starter", "diode")
        note = ca_main.default_start(args)
        self.assertEqual(args.start, "starter")
        self.assertIn("no random start", note)
        self.assertIn("diode", note)
        for argv in (("--automaton", "wireworld", "--start", "saved"), ("--automaton", "life")):
            args = parse(*argv)
            before = args.start
            self.assertIsNone(ca_main.default_start(args))
            self.assertEqual(args.start, before, argv)

    def test_saved_wireworld_patterns_use_four_states(self) -> None:
        document = {"patterns": [{"name": "wire", "automaton": "wireworld", "rle": "x = 4, y = 1, rule = WireWorld\nBA2C!"}]}
        validate_document(document)
        config = {"RGB_MATRIX_PROGRAM_CONFIG": json.dumps(document)}
        args = parse("--automaton", "wireworld", "--start", "saved", "--saved-pattern", "wire")
        plan = ca_main.resolve_start(args, SIZE, SIZE, environ=config)
        self.assertEqual(sorted(plan.board[plan.board > 0].tolist()), [1, 2, 3, 3])
        self.assertEqual(AUTOMATON_STATES["wireworld"], 4)
        bad = {"patterns": [{"name": "x", "automaton": "wireworld", "rle": "x = 1, y = 1\nD!"}]}
        with self.assertRaisesRegex(ValueError, "wireworld has 0-3"):
            validate_document(bad)


class PaletteTests(unittest.TestCase):
    """C6 (D-039)."""

    def test_builtins_and_custom_use_the_wire_roles(self) -> None:
        self.assertEqual(AUTOMATON_ROLES["wireworld"], WIRE_ROLES)
        self.assertEqual(palette_names("wireworld"), ("classic", "copper", "circuit", "custom"))
        for name, colors in BUILTIN["wireworld"].items():
            # The wire is always lit: dimmer than the head (D-039).
            self.assertLess(sum(resolve("wireworld", name)["wire"]), sum(resolve("wireworld", name)["head"]), name)
            self.assertEqual(set(colors), set(WIRE_ROLES))
        validate_document({"patterns": [], "palettes": {"wireworld": BUILTIN["wireworld"]["copper"]}})
        with self.assertRaisesRegex(ValueError, "head"):
            validate_document({"patterns": [], "palettes": {"wireworld": BUILTIN["brians-brain"]["neon"]}})

    def test_render_plan_has_no_age_mode(self) -> None:
        colors = resolve("wireworld", "classic")
        for age_mode in (False, True):
            background, table, ages = render_plan("wireworld", colors, age_mode, 4)
            self.assertEqual((background, ages), (colors["dead"], False))
            self.assertEqual(table, [None, colors["head"], colors["tail"], colors["wire"]])

    def test_the_runner_draws_and_recolors_live(self) -> None:
        runner = make_runner("--automaton", "wireworld", "--start", "starter", "--palette", "classic")
        runner.show_current()
        classic = resolve("wireworld", "classic")
        self.assertEqual(runner.swaps[-1].colors, {classic["head"], classic["tail"], classic["wire"]})
        self.assertEqual(len(runner.swaps[-1].lit), int(np.count_nonzero(runner.board)))
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        live.apply("command", action("set_palette", {"palette": "circuit", "age_mode": False}))
        circuit = resolve("wireworld", "circuit")
        self.assertEqual(runner.swaps[-1].colors, {circuit["head"], circuit["tail"], circuit["wire"]})
        with self.assertRaisesRegex(Exception, "unknown palette"):
            live.apply("command", action("set_palette", {"palette": "electric", "age_mode": False}))

    def test_the_snapshot_names_wireworld(self) -> None:
        runner = make_runner("--automaton", "wireworld", "--start", "starter", "--starter", "or-gate", "--palette", "copper")
        state = LiveControl(runner, run_id="1").snapshot()["state"]
        self.assertEqual((state["automaton"], state["states"], state["rule"]), ("wireworld", 4, "WireWorld"))


if __name__ == "__main__":
    unittest.main()
