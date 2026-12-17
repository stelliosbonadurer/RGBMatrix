"""Cellular automata M9: the 1-D elementary rules (D-047 to D-050).

C1 to C5 of the elementary plan. The page side is
tests/js/cellular_automata_elementary.test.mjs; the JS copies of the palettes,
constants, rule check, and one-row patterns are pinned by tests/test_web_pages.py.
"""

from __future__ import annotations

import json
import tracemalloc
import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import AUTOMATON_STATES, validate_document
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.library import one_cell_row, place_row, random_row
from my_programs.cellular_automata.live import LiveControl
from my_programs.cellular_automata.palettes import (
    AUTOMATON_ROLES,
    BUILTIN,
    ELEMENTARY_ROLES,
    palette_names,
    render_plan,
    resolve,
)
from my_programs.cellular_automata.rule_notation import (
    ELEMENTARY,
    ELEMENTARY_RULES,
    check_elementary_rule,
    check_start,
)
from my_programs.cellular_automata.rules import ElementaryRule
from matrix_controller.definitions import CELLULAR_AUTOMATA_ELEMENTARY_RULES
from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import RuntimeControlError
from matrix_controller.schema import ValidationError
from tests.test_cellular_automata_ant import PixelCanvas, frame_rows
from tests.test_cellular_automata_automata import make_runner
from tests.test_cellular_automata_live import action
from tests.test_cellular_automata_main import parse

SIZE = 64
NEWEST = SIZE - 1
MIDDLE = SIZE // 2
# Rule 30's center column from one cell (OEIS A051023).
RULE_30_CENTER = [1, 1, 0, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 1, 1]
# Rule 110's first rows from one cell, as drawn by Wolfram (it grows to the left).
RULE_110_ROWS = ["1", "11", "111", "1101", "11111", "110001", "1110011", "11010111"]


def reference_row(row: list[int], number: int) -> list[int]:
    """One generation by the definition, on a ring: bit 4l + 2c + r of the rule."""
    width = len(row)
    return [(number >> (4 * row[(x - 1) % width] + 2 * row[x] + row[(x + 1) % width])) & 1 for x in range(width)]


def bits(row: np.ndarray, start: int, end: int) -> str:
    return "".join(str(int(value)) for value in row[start:end])


def newest_rows(number: int, start: np.ndarray, steps: int) -> list[np.ndarray]:
    engine = Engine(ElementaryRule(number), start)
    rows = [engine.board[NEWEST].copy()]
    for _ in range(steps):
        engine.step()
        rows.append(engine.board[NEWEST].copy())
    return rows


class RuleTests(unittest.TestCase):
    """C1 (D-047)."""

    def test_rule_numbers_and_notation(self) -> None:
        rule = ElementaryRule(110)
        self.assertEqual((rule.automaton, rule.states, rule.notation), (ELEMENTARY, 2, "W110"))
        self.assertEqual(rule.table().tolist(), [0, 1, 1, 1, 0, 1, 1, 0])
        self.assertEqual(ElementaryRule(0).table().tolist(), [0] * 8)
        self.assertEqual(ElementaryRule(255).table().tolist(), [1] * 8)
        for bad in (256, -1, True, 3.0, "30"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "0-255"):
                check_elementary_rule(bad)  # type: ignore[arg-type]
        self.assertEqual(ELEMENTARY_RULES, CELLULAR_AUTOMATA_ELEMENTARY_RULES)

    def test_rule_30_center_column(self) -> None:
        rows = newest_rows(30, one_cell_row(SIZE, SIZE), len(RULE_30_CENTER) - 1)
        self.assertEqual([int(row[MIDDLE]) for row in rows], RULE_30_CENTER)

    def test_rule_90_draws_sierpinski_rows(self) -> None:
        # Row n is Pascal's triangle mod 2: 2^popcount(n) live cells, at offsets k
        # with n + k even and C(n, (n + k) / 2) odd. Before the row wraps (n < 32).
        rows = newest_rows(90, one_cell_row(SIZE, SIZE), 31)
        for n, row in enumerate(rows):
            live = {int(x) - MIDDLE for x in np.nonzero(row)[0]}
            expected = {k for k in range(-n, n + 1) if (n + k) % 2 == 0 and ((n + k) // 2) & ~n == 0}
            self.assertEqual(live, expected, n)
            self.assertEqual(len(live), 2 ** bin(n).count("1"), n)

    def test_rule_110_first_rows(self) -> None:
        rows = newest_rows(110, one_cell_row(SIZE, SIZE), len(RULE_110_ROWS) - 1)
        for n, (row, expected) in enumerate(zip(rows, RULE_110_ROWS)):
            self.assertEqual(bits(row, MIDDLE - len(expected) + 1, MIDDLE + 1), expected, n)
            self.assertEqual(int(np.count_nonzero(row)), expected.count("1"), n)

    def test_every_rule_matches_the_reference_on_a_wrapping_row(self) -> None:
        for number in range(256):
            start = random_row(SIZE, SIZE, 50, seed=number)
            row = start[NEWEST].tolist()
            for n, got in enumerate(newest_rows(number, start, 12)):
                self.assertEqual(got.tolist(), row, (number, n))
                row = reference_row(row, number)

    def test_the_waterfall_scrolls_up_one_row_per_generation(self) -> None:
        engine = Engine(ElementaryRule(30), random_row(SIZE, SIZE, 40, seed=5))
        for _ in range(80):
            before = engine.board.copy()
            engine.step()
            np.testing.assert_array_equal(engine.board[:-1], before[1:])
            self.assertEqual(engine.board[NEWEST].tolist(), reference_row(before[NEWEST].tolist(), 30))


class HotPathTests(unittest.TestCase):
    """C2: an elementary step allocates under 2 KB."""

    def test_steps_allocate_no_arrays(self) -> None:
        for number in (30, 90, 110):
            engine = Engine(ElementaryRule(number), random_row(SIZE, SIZE, 50, seed=1))
            engine.step()
            tracemalloc.start()
            try:
                base = tracemalloc.get_traced_memory()[0]
                for _ in range(10):
                    engine.step()
                peak = tracemalloc.get_traced_memory()[1] - base
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 2048, number)


class HistoryAndEditTests(unittest.TestCase):
    """C3 (D-049)."""

    def test_step_back_and_forward_restore_the_waterfall(self) -> None:
        engine = Engine(ElementaryRule(110), random_row(SIZE, SIZE, 50, seed=2), history_capacity=50)
        boards = [engine.board.copy()]
        for _ in range(120):
            engine.step()
            boards.append(engine.board.copy())
        for back in range(1, 50):
            self.assertTrue(engine.step_back())
            np.testing.assert_array_equal(engine.board, boards[-1 - back])
        self.assertFalse(engine.step_back())
        for forward in range(49):
            engine.step()
            np.testing.assert_array_equal(engine.board, boards[-49 + forward])

    def test_a_filled_identity_waterfall_and_a_dead_row_pause_as_still(self) -> None:
        # Rule 204 keeps each cell: still once the row fills every line (64 steps).
        engine = Engine(ElementaryRule(204), random_row(SIZE, SIZE, 50, seed=3))
        self.assertEqual([engine.step() for _ in range(64)], [False] * 63 + [True])
        # Rule 0 kills the row; the last live cell scrolls off at step 64.
        engine = Engine(ElementaryRule(0), one_cell_row(SIZE, SIZE))
        self.assertEqual([engine.step() for _ in range(65)], [False] * 64 + [True])
        runner = make_runner("--automaton", "elementary", "--elementary-rule", "0", "--start", "one-cell", "--palette", "snow")
        for _ in range(65):
            runner.tick()
        self.assertEqual((runner.held, runner.reason, runner.generation), (True, "still", 65))

    def test_an_edit_of_the_newest_row_grows_and_older_rows_are_refused(self) -> None:
        runner = make_runner("--automaton", "elementary", "--elementary-rule", "90", "--start", "one-cell", "--palette", "snow")
        live = LiveControl(runner, run_id="7")
        for _ in range(10):
            runner.tick()
        live.apply("command", action("pause"))
        frame = live.apply("command", action("get_frame"))["frame"]
        self.assertNotIn("ants", frame)
        board = runner.board.copy()
        before = runner.generation
        # Older rows changed: refused, nothing kept.
        older = board.copy()
        older[0, 0] = 1
        with self.assertRaisesRegex(RuntimeControlError, "newest"):
            live.apply("command", action("set_frame", {"rows": frame_rows(older)}))
        np.testing.assert_array_equal(runner.board, board)
        self.assertFalse(runner.edited)
        # The newest row replaced by one cell at x = 5: an edit, same generation.
        edited = board.copy()
        edited[NEWEST] = 0
        edited[NEWEST, 5] = 1
        reply = live.apply("command", action("set_frame", {"rows": frame_rows(edited)}))
        self.assertTrue(reply["state"]["edited"])
        self.assertEqual(runner.generation, before)
        np.testing.assert_array_equal(runner.board, edited)
        # The next generation grows from the edit; stepping back returns to it.
        live.apply("command", action("step_forward"))
        self.assertEqual(np.nonzero(runner.board[NEWEST])[0].tolist(), [4, 6])
        np.testing.assert_array_equal(runner.board[:-1], edited[1:])
        self.assertTrue(live.apply("command", action("step_back"))["state"]["edited"])
        np.testing.assert_array_equal(runner.board, edited)
        # Ants are Langton's alone.
        with self.assertRaisesRegex(RuntimeControlError, "only Langton's Ant"):
            live.apply("command", action("set_frame", {"rows": frame_rows(edited), "ants": []}))

    def test_the_engine_refuses_an_edit_above_the_newest_row(self) -> None:
        engine = Engine(ElementaryRule(30), one_cell_row(SIZE, SIZE))
        board = engine.board.copy()
        board[10, 10] = 1
        with self.assertRaisesRegex(ValueError, "newest"):
            engine.edit(board)
        self.assertEqual(len(engine.history), 1)


class LaunchTests(unittest.TestCase):
    """C4 (D-047, D-048)."""

    def _argv(self, values: dict):
        definition = build_default_registry().get("cellular_automata")
        definition.validate_parameters(values)
        matrix = {parameter.name: parameter.default for parameter in definition.matrix_parameters}
        argv = definition.build_argv("/fixed/python", values, matrix_values=matrix)
        app = ca_main.NativeMatrixApp()
        ca_main.add_arguments(app.parser)
        return app.parser.parse_args(argv[2:])

    def test_one_cell_and_random_row_starts_round_trip(self) -> None:
        args = self._argv({"automaton": "elementary", "elementary_rule": 90, "start": "one-cell", "palette": "rose"})
        plan = ca_main.resolve_start(args, SIZE, SIZE)
        # main imports the package as ``cellular_automata``: compare notations.
        self.assertEqual((plan.rule.notation, plan.rule.states, plan.source), ("W90", 2, "one cell"))
        self.assertEqual(list(zip(*np.nonzero(plan.board))), [(NEWEST, MIDDLE)])
        args = self._argv({"automaton": "elementary", "seed": 9, "density": 40, "palette": "snow"})
        plan = ca_main.resolve_start(args, SIZE, SIZE)
        self.assertEqual(plan.rule.notation, "W30")
        self.assertEqual((plan.seed, int(np.count_nonzero(plan.board[:-1]))), (9, 0))
        np.testing.assert_array_equal(plan.board, random_row(SIZE, SIZE, 40, 9))
        self.assertTrue(10 < int(np.count_nonzero(plan.board[NEWEST])) < 40)
        np.testing.assert_array_equal(ca_main.resolve_start(args, SIZE, SIZE).board, plan.board)

    def test_bad_rules_and_starts_are_refused(self) -> None:
        definition = build_default_registry().get("cellular_automata")
        for values, pattern in (
            ({"automaton": "elementary", "palette": "snow", "elementary_rule": 256}, "elementary_rule"),
            ({"palette": "white", "elementary_rule": -1}, "elementary_rule"),
            ({"automaton": "elementary", "palette": "snow", "start": "library"}, "start.*Life patterns.*one cell"),
            ({"automaton": "elementary", "palette": "snow", "start": "starter"}, "start.*Wireworld's"),
            ({"automaton": "elementary", "palette": "white"}, "palette.*not a elementary palette"),
            ({"start": "one-cell"}, "start.*one-cell start is for the 1-D"),
            ({"automaton": "wireworld", "palette": "classic", "start": "one-cell"}, "start.*one-cell"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(ValidationError, pattern):
                definition.validate_parameters(values)
        for argv, pattern in (
            (("--automaton", "elementary", "--start", "library"), "Life patterns"),
            (("--automaton", "cyclic", "--start", "one-cell"), "one-cell"),
        ):
            with self.subTest(argv=argv), self.assertRaisesRegex(ValueError, pattern):
                ca_main.resolve_start(parse(*argv), SIZE, SIZE)
        for start in ("random", "one-cell", "saved"):
            check_start(ELEMENTARY, start)

    def test_a_saved_pattern_is_one_row_on_the_newest_row(self) -> None:
        document = {"patterns": [{"name": "dots", "automaton": "elementary", "rle": "x = 5, y = 1, rule = W90\no3bo!"}]}
        validate_document(document)
        config = {"RGB_MATRIX_PROGRAM_CONFIG": json.dumps(document)}
        args = parse("--automaton", "elementary", "--start", "saved", "--saved-pattern", "dots", "--palette", "snow")
        plan = ca_main.resolve_start(args, SIZE, SIZE, environ=config)
        left = (SIZE - 5) // 2
        self.assertEqual(list(zip(*np.nonzero(plan.board))), [(NEWEST, left), (NEWEST, left + 4)])
        # The launch's rule wins over the header's (a note for the fixed automata).
        self.assertEqual(plan.rule.notation, "W30")
        self.assertEqual(AUTOMATON_STATES[ELEMENTARY], 2)

    def test_patterns_taller_than_a_row_or_with_other_states_are_refused(self) -> None:
        for rle, pattern in (
            ("x = 2, y = 2\no$bo!", "2 rows high; an elementary pattern is one row"),
            ("x = 2, y = 1\n.A!", None),
            ("x = 2, y = 1\n.B!", "state 2"),
        ):
            document = {"patterns": [{"name": "x", "automaton": "elementary", "rle": rle}]}
            with self.subTest(rle=rle):
                if pattern is None:
                    validate_document(document)
                else:
                    with self.assertRaisesRegex(ValueError, pattern):
                        validate_document(document)
        # Life keeps 2-D patterns; an empty elementary pattern saves.
        validate_document({"patterns": [{"name": "x", "automaton": "life", "rle": "x = 2, y = 2\no$bo!"}]})
        validate_document({"patterns": [{"name": "x", "automaton": "elementary", "rle": "x = 0, y = 0\n!"}]})
        with self.assertRaisesRegex(ValueError, "one row"):
            place_row(np.ones((2, 3), dtype=np.uint8), SIZE, SIZE)
        self.assertEqual(int(np.count_nonzero(place_row(np.zeros((0, 0), dtype=np.uint8), SIZE, SIZE))), 0)


class PaletteTests(unittest.TestCase):
    """C5 (D-050)."""

    def test_builtins_and_custom_use_the_elementary_roles(self) -> None:
        self.assertEqual(AUTOMATON_ROLES[ELEMENTARY], ELEMENTARY_ROLES)
        self.assertEqual(palette_names(ELEMENTARY), ("snow", "phosphor", "rose", "custom"))
        validate_document({"patterns": [], "palettes": {ELEMENTARY: {"dead": "#000010", "alive": "#ff0000"}}})
        with self.assertRaisesRegex(ValueError, "dead, alive"):
            validate_document({"patterns": [], "palettes": {ELEMENTARY: BUILTIN["life"]["white"]}})
        for age_mode in (False, True):
            snow = resolve(ELEMENTARY, "snow")
            background, table, ages = render_plan(ELEMENTARY, snow, age_mode, 2)
            self.assertEqual((background, table, ages), (snow["dead"], [None, snow["alive"]], False))

    def test_the_runner_draws_the_waterfall_and_recolors_live(self) -> None:
        args = parse("--automaton", "elementary", "--elementary-rule", "90", "--start", "one-cell", "--palette", "snow")
        plan = ca_main.resolve_start(args, SIZE, SIZE)
        canvas = PixelCanvas()
        runner = ca_main.Runner(Engine(plan.rule, plan.board), canvas, lambda c: c, log=lambda _m: None, palette="snow")
        for _ in range(20):
            runner.tick()
        cells = {(int(x), int(y)) for y, x in zip(*np.nonzero(runner.board))}
        self.assertEqual(set(canvas.pixels), cells)
        self.assertEqual(set(canvas.pixels.values()), {resolve(ELEMENTARY, "snow")["alive"]})
        live = LiveControl(runner, run_id="7")
        live.apply("command", action("pause"))
        live.apply("command", action("set_palette", {"palette": "phosphor", "age_mode": False}))
        self.assertEqual(set(canvas.pixels.values()), {resolve(ELEMENTARY, "phosphor")["alive"]})
        state = live.snapshot()["state"]
        self.assertEqual((state["automaton"], state["states"], state["rule"]), (ELEMENTARY, 2, "W90"))


if __name__ == "__main__":
    unittest.main()
