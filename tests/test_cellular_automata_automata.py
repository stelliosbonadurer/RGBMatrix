"""Cellular automata M6: Brian's Brain and the cyclic automaton (D-030 to D-035).

C1 to C6 and C8 of the brians-brain-and-cyclic plan. The page side is
tests/js/cellular_automata*.test.mjs; the JS copies of the palettes and states are
pinned by tests/test_web_pages.py.
"""

from __future__ import annotations

import json
import tracemalloc
import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import AUTOMATON_STATES, validate_document
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.library import random_states
from my_programs.cellular_automata.live import LiveControl
from my_programs.cellular_automata.palettes import (
    ALIVE_BASE,
    AUTOMATON_ROLES,
    BUILTIN,
    CUSTOM_DEFAULT,
    TRAIL_GENERATIONS,
    check_palette,
    cyclic_colors,
    palette_names,
    parse_hex,
    render_plan,
    resolve,
)
from my_programs.cellular_automata.rule_notation import AUTOMATA, NEIGHBORHOOD_SIZES, check_cyclic
from my_programs.cellular_automata.rules import BrainRule, CyclicRule
from matrix_controller.definitions import (
    CELLULAR_AUTOMATA_AUTOMATA,
    CELLULAR_AUTOMATA_NEIGHBORHOODS,
    application_parameters,
)
from matrix_controller.registry import build_default_registry
from matrix_controller.schema import ValidationError
from tests.test_cellular_automata_live import action
from tests.test_cellular_automata_main import FakeCanvas, parse

# The 2x2 Brian's Brain spaceship: a dying pair behind a firing pair, moving down.
SPACESHIP = ((10, 20, 2), (10, 21, 2), (11, 20, 1), (11, 21, 1))


def board_of(cells, size: int = 64) -> np.ndarray:
    board = np.zeros((size, size), dtype=np.uint8)
    for row, column, state in cells:
        board[row, column] = state
    return board


def reference_cyclic(board: np.ndarray, colors: int, threshold: int, neighborhood: str) -> np.ndarray:
    """One generation by the definition, with np.roll for the wrapping edges."""
    if neighborhood == "von-neumann":
        offsets = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    else:
        offsets = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]
    successor = (board.astype(np.int64) + 1) % colors
    count = sum((np.roll(board, offset, axis=(0, 1)) == successor).astype(np.int64) for offset in offsets)
    return np.where(count >= threshold, successor, board).astype(np.uint8)


def reference_brain(board: np.ndarray) -> np.ndarray:
    firing = (board == 1).astype(np.int64)
    count = sum(
        np.roll(firing, (dy, dx), axis=(0, 1))
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if (dy, dx) != (0, 0)
    )
    nxt = np.zeros_like(board)
    nxt[(board == 0) & (count == 2)] = 1
    nxt[board == 1] = 2
    return nxt


def make_runner(*argv: str):
    args = parse(*argv)
    plan = ca_main.resolve_start(args, 64, 64)
    engine = Engine(plan.rule, plan.board, ants=plan.ants)
    canvases = [FakeCanvas(), FakeCanvas()]
    swaps: list[FakeCanvas] = []

    def swap(canvas):
        swaps.append(canvas)
        return canvases[len(swaps) % 2]

    runner = ca_main.Runner(engine, canvases[0], swap, log=lambda _m: None, palette=args.palette, age_mode=args.age_mode)
    runner.swaps = swaps  # type: ignore[attr-defined]
    return runner


class BrainRuleTests(unittest.TestCase):
    """C1."""

    def test_states_cycle_firing_dying_off_and_birth_needs_exactly_two(self) -> None:
        table = BrainRule().table()
        for count in range(9):
            self.assertEqual(table[count], 1 if count == 2 else 0, count)
            self.assertEqual(table[9 + count], 2, count)
            self.assertEqual(table[18 + count], 0, count)

    def test_spaceship_moves_one_cell_per_generation_and_wraps(self) -> None:
        start = board_of(SPACESHIP)
        engine = Engine(BrainRule(), start)
        for generation in range(1, 64):
            engine.step()
            np.testing.assert_array_equal(engine.board, np.roll(start, generation, axis=0), generation)
        engine.step()
        np.testing.assert_array_equal(engine.board, start)

    def test_matches_the_definition_on_a_random_board(self) -> None:
        board = (np.random.default_rng(3).random((64, 64)) < 0.3).astype(np.uint8)
        engine = Engine(BrainRule(), board)
        expected = board
        for generation in range(40):
            expected = reference_brain(expected)
            engine.step()
            np.testing.assert_array_equal(engine.board, expected, generation)

    def test_dying_cells_count_as_off_for_births(self) -> None:
        # Two dying cells next to an off cell: nothing is born.
        engine = Engine(BrainRule(), board_of(((5, 5, 2), (5, 7, 2))))
        engine.step()
        self.assertEqual(int(np.count_nonzero(engine.board)), 0)
        self.assertTrue(engine.step())  # still: empty twice


class CyclicRuleTests(unittest.TestCase):
    """C2."""

    def test_options_are_checked(self) -> None:
        check_cyclic(16, 4, "von-neumann")
        check_cyclic(3, 8, "moore")
        for colors, threshold, neighborhood in ((2, 1, "moore"), (17, 1, "moore"), (8, 5, "von-neumann"), (8, 0, "moore"), (8, 1, "hex")):
            with self.subTest(colors=colors, threshold=threshold, neighborhood=neighborhood):
                with self.assertRaises(ValueError):
                    CyclicRule(colors, threshold, neighborhood)
        self.assertEqual(CyclicRule(12, 1).notation, "R1/T1/C12/NN")
        self.assertEqual(CyclicRule(8, 3, "moore").notation, "R1/T3/C8/NM")

    def test_a_cell_advances_only_at_the_threshold(self) -> None:
        # A cell in state 0 with k von Neumann neighbors in state 1.
        for threshold in (1, 2, 3, 4):
            for neighbors in range(5):
                with self.subTest(threshold=threshold, neighbors=neighbors):
                    board = np.full((8, 8), 5, dtype=np.uint8)
                    board[4, 4] = 0
                    for row, column in ((3, 4), (5, 4), (4, 3), (4, 5))[:neighbors]:
                        board[row, column] = 1
                    engine = Engine(CyclicRule(8, threshold), board)
                    engine.step()
                    self.assertEqual(int(engine.board[4, 4]), 1 if neighbors >= threshold else 0)

    def test_the_last_color_advances_to_zero_across_the_edge(self) -> None:
        board = np.full((8, 8), 3, dtype=np.uint8)
        board[0, 0] = 5  # the last of 6 colors
        board[7, 0] = 0  # its neighbor across the top edge holds the successor
        engine = Engine(CyclicRule(6, 1), board)
        engine.step()
        self.assertEqual(int(engine.board[0, 0]), 0)

    def test_moore_counts_diagonals_and_von_neumann_does_not(self) -> None:
        board = np.full((8, 8), 4, dtype=np.uint8)
        board[4, 4] = 0
        board[3, 3] = 1  # a diagonal neighbor
        moore = Engine(CyclicRule(8, 1, "moore"), board)
        von_neumann = Engine(CyclicRule(8, 1, "von-neumann"), board)
        moore.step()
        von_neumann.step()
        self.assertEqual((int(moore.board[4, 4]), int(von_neumann.board[4, 4])), (1, 0))

    def test_matches_the_definition_on_random_boards(self) -> None:
        for colors, threshold, neighborhood in ((12, 1, "von-neumann"), (3, 3, "moore"), (16, 2, "moore"), (5, 2, "von-neumann")):
            with self.subTest(colors=colors, threshold=threshold, neighborhood=neighborhood):
                board = random_states(64, 64, colors, seed=colors)
                engine = Engine(CyclicRule(colors, threshold, neighborhood), board)
                expected = board
                for generation in range(30):
                    expected = reference_cyclic(expected, colors, threshold, neighborhood)
                    engine.step()
                    np.testing.assert_array_equal(engine.board, expected, generation)

    def test_a_fixated_board_is_a_still_board(self) -> None:
        board = random_states(64, 64, 16, seed=1)
        engine = Engine(CyclicRule(16, 8, "moore"), board)
        self.assertTrue(engine.step())  # nothing has 8 successor neighbors

    def test_random_states_are_uniform_and_seeded(self) -> None:
        first = random_states(64, 64, 12, seed=9)
        np.testing.assert_array_equal(first, random_states(64, 64, 12, seed=9))
        self.assertEqual((int(first.min()), int(first.max())), (0, 11))
        self.assertEqual(first.dtype, np.uint8)


class HotPathTests(unittest.TestCase):
    """C3: a step allocates under 2 KB for every automaton, ages included."""

    def test_steps_allocate_no_arrays(self) -> None:
        cases = (
            (BrainRule(), (np.random.default_rng(5).random((64, 64)) < 0.3).astype(np.uint8)),
            (CyclicRule(12, 1), random_states(64, 64, 12, seed=5)),
            (CyclicRule(16, 3, "moore"), random_states(64, 64, 16, seed=5)),
        )
        for rule, board in cases:
            with self.subTest(rule=rule.notation):
                engine = Engine(rule, board)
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


class HistoryAndAgeTests(unittest.TestCase):
    """C4."""

    def test_step_back_and_forward_replay_both_automata(self) -> None:
        for rule, board in (
            (BrainRule(), (np.random.default_rng(2).random((64, 64)) < 0.3).astype(np.uint8)),
            (CyclicRule(10, 1), random_states(64, 64, 10, seed=2)),
        ):
            with self.subTest(rule=rule.notation):
                engine = Engine(rule, board)
                boards = [engine.board.copy()]
                for _ in range(12):
                    engine.step()
                    boards.append(engine.board.copy())
                for back in range(1, 6):
                    self.assertTrue(engine.step_back())
                    np.testing.assert_array_equal(engine.board, boards[-1 - back])
                for forward in range(5):
                    engine.step()
                    np.testing.assert_array_equal(engine.board, boards[-5 + forward])

    def test_brain_ages_mark_firing_dying_and_trails(self) -> None:
        engine = Engine(BrainRule(), board_of(SPACESHIP))
        start_ages = engine.ages.copy()
        self.assertEqual(int(start_ages[11, 20]), ALIVE_BASE)  # firing
        self.assertEqual(int(start_ages[10, 20]), ALIVE_BASE + 1)  # dying
        for _ in range(TRAIL_GENERATIONS + 2):
            engine.step()
        # The ship moved down 6 rows; the row it left 5 steps ago is a fading trail.
        ages = engine.ages
        self.assertEqual(int(ages[17, 20]), ALIVE_BASE)
        self.assertEqual(int(ages[16, 20]), ALIVE_BASE + 1)
        for since in range(1, TRAIL_GENERATIONS + 1):
            self.assertEqual(int(ages[16 - since, 20]), since, since)
        self.assertEqual(int(ages[16 - TRAIL_GENERATIONS - 1, 20]), 0)
        saved = ages.copy()
        engine.step()
        engine.step_back()
        np.testing.assert_array_equal(engine.ages, saved)

    def test_a_brain_edit_keeps_ages_and_erased_cells_start_a_trail(self) -> None:
        engine = Engine(BrainRule(), board_of(SPACESHIP))
        edited = engine.board.copy()
        edited[11, 20] = 0  # erase a firing cell
        edited[30, 30] = 2  # draw a dying cell
        self.assertTrue(engine.edit(edited))
        self.assertEqual((int(engine.ages[11, 20]), int(engine.ages[30, 30])), (1, ALIVE_BASE + 1))
        self.assertEqual(int(engine.ages[11, 21]), ALIVE_BASE)

    def test_cyclic_has_no_ages(self) -> None:
        engine = Engine(CyclicRule(8, 1), random_states(16, 16, 8, seed=1))
        engine.step()
        edited = engine.board.copy()
        edited[0, 0] = (edited[0, 0] + 1) % 8
        engine.edit(edited)
        self.assertEqual(int(np.count_nonzero(engine.ages)), 0)

    def test_set_frame_refuses_states_the_run_lacks(self) -> None:
        for argv, states in (
            (("--automaton", "brians-brain", "--palette", "electric", "--seed", "1"), 3),
            (("--automaton", "cyclic", "--palette", "rainbow", "--cyclic-colors", "5", "--seed", "1"), 5),
        ):
            with self.subTest(states=states):
                runner = make_runner(*argv)
                live = LiveControl(runner, run_id="7")
                live.apply("command", action("pause"))
                frame = live.apply("command", action("get_frame"))["frame"]
                digits = "".join(frame["rows"])
                too_high = format(states, "x") + digits[1:]
                rows = [too_high[i : i + 128] for i in range(0, len(too_high), 128)]
                with self.assertRaisesRegex(Exception, f"0-{states - 1}"):
                    live.apply("command", action("set_frame", {"rows": rows}))
                allowed = format(states - 1, "x") + digits[1:]
                rows = [allowed[i : i + 128] for i in range(0, len(allowed), 128)]
                live.apply("command", action("set_frame", {"rows": rows}))
                self.assertEqual(int(runner.board[0, 0]), states - 1)


class LaunchTests(unittest.TestCase):
    """C5."""

    def test_launch_choices_are_pinned_to_the_program(self) -> None:
        self.assertEqual(CELLULAR_AUTOMATA_AUTOMATA, AUTOMATA)
        self.assertEqual(set(AUTOMATON_STATES), set(AUTOMATA))
        self.assertEqual(set(AUTOMATON_ROLES), set(AUTOMATA))
        self.assertEqual(set(BUILTIN), set(AUTOMATA))
        self.assertEqual(CELLULAR_AUTOMATA_NEIGHBORHOODS, tuple(NEIGHBORHOOD_SIZES))
        by_name = {p.name: p for p in application_parameters("cellular_automata")}
        self.assertEqual(by_name["cyclic_threshold"].maximum, max(NEIGHBORHOOD_SIZES.values()))
        self.assertEqual(by_name["cyclic_colors"].maximum, AUTOMATON_STATES["cyclic"])

    def _argv(self, values: dict):
        definition = build_default_registry().get("cellular_automata")
        definition.validate_parameters(values)
        matrix = {parameter.name: parameter.default for parameter in definition.matrix_parameters}
        argv = definition.build_argv("/fixed/python", values, matrix_values=matrix)
        app = ca_main.NativeMatrixApp()
        ca_main.add_arguments(app.parser)
        return app.parser.parse_args(argv[2:])

    def test_brain_round_trips_from_random(self) -> None:
        args = self._argv({"automaton": "brians-brain", "palette": "neon", "density": 25, "seed": 8, "age_mode": True})
        plan = ca_main.resolve_start(args, 64, 64)
        self.assertEqual((plan.rule.notation, plan.seed, plan.rule.states), ("B2/S/C3", 8, 3))
        np.testing.assert_array_equal(plan.board, ca_main.random_board(64, 64, 25, 8))
        self.assertEqual(plan.notes, [])

    def test_cyclic_round_trips_from_random(self) -> None:
        args = self._argv({
            "automaton": "cyclic", "palette": "ocean", "cyclic_colors": 9,
            "cyclic_threshold": 3, "cyclic_neighborhood": "moore", "seed": 4,
        })
        plan = ca_main.resolve_start(args, 64, 64)
        # main imports the package as ``cellular_automata``, so compare notations.
        self.assertEqual(plan.rule.notation, CyclicRule(9, 3, "moore").notation)
        np.testing.assert_array_equal(plan.board, random_states(64, 64, 9, 4))
        self.assertIn("9 colors", plan.source)

    def test_the_registry_refuses_what_the_run_cannot_do(self) -> None:
        definition = build_default_registry().get("cellular_automata")
        refused = (
            ({"automaton": "cyclic", "palette": "rainbow", "cyclic_threshold": 5}, "cyclic_threshold.*4 neighbors"),
            ({"automaton": "brians-brain", "palette": "electric", "start": "library"}, "start.*Life patterns"),
            ({"automaton": "cyclic", "palette": "white"}, "palette.*not a cyclic palette"),
            ({"automaton": "life", "palette": "neon"}, "palette.*not a life palette"),
        )
        for values, pattern in refused:
            with self.subTest(values=values), self.assertRaisesRegex(ValidationError, pattern):
                definition.validate_parameters(values)
        # Hidden cyclic fields don't block another automaton's launch.
        definition.validate_parameters({"automaton": "life", "cyclic_threshold": 8})
        definition.validate_parameters({"automaton": "cyclic", "palette": "custom", "cyclic_threshold": 8, "cyclic_neighborhood": "moore"})

    def test_saved_patterns_use_the_automaton_states(self) -> None:
        document = {"patterns": [
            {"name": "ship", "automaton": "brians-brain", "rle": "x = 2, y = 2, rule = B2/S/C3\n2B$2A!"},
            {"name": "swirl", "automaton": "cyclic", "rle": "x = 3, y = 1, rule = R1/T1/C8/NN\nAGO!"},
        ]}
        validate_document(document)
        config = {"RGB_MATRIX_PROGRAM_CONFIG": json.dumps(document)}
        args = parse("--automaton", "brians-brain", "--start", "saved", "--saved-pattern", "ship")
        plan = ca_main.resolve_start(args, 64, 64, environ=config)
        self.assertEqual(sorted(plan.board[plan.board > 0].tolist()), [1, 1, 2, 2])
        self.assertEqual(plan.rule.notation, BrainRule.notation)
        args = parse("--automaton", "cyclic", "--start", "saved", "--saved-pattern", "swirl", "--cyclic-colors", "16")
        plan = ca_main.resolve_start(args, 64, 64, environ=config)
        self.assertEqual(sorted(plan.board[plan.board > 0].tolist()), [1, 7, 15])
        # Fewer colors than the pattern uses: refused, never wrapped (D-034).
        args = parse("--automaton", "cyclic", "--start", "saved", "--saved-pattern", "swirl", "--cyclic-colors", "8")
        with self.assertRaisesRegex(ValueError, "state 15"):
            ca_main.resolve_start(args, 64, 64, environ=config)
        bad = {"patterns": [{"name": "x", "automaton": "brians-brain", "rle": "x = 1, y = 1\nC!"}]}
        with self.assertRaisesRegex(ValueError, "brians-brain has 0-2"):
            validate_document(bad)

    def test_a_library_start_is_life_only(self) -> None:
        args = parse("--automaton", "cyclic", "--start", "library")
        with self.assertRaisesRegex(ValueError, "Life patterns"):
            ca_main.resolve_start(args, 64, 64)

    def test_a_life_rule_choice_is_noted_and_ignored(self) -> None:
        plan = ca_main.resolve_start(parse("--automaton", "brians-brain", "--rule", "highlife", "--seed", "1"), 64, 64)
        self.assertEqual(plan.rule.notation, BrainRule.notation)
        self.assertEqual(len(plan.notes), 1)


class PaletteTests(unittest.TestCase):
    """C6."""

    def test_builtins_give_each_automaton_its_roles(self) -> None:
        for automaton, palettes in BUILTIN.items():
            self.assertTrue(2 <= len(palettes) <= 4, automaton)
            for name, colors in palettes.items():
                roles = AUTOMATON_ROLES[automaton]
                self.assertEqual(check_palette(colors, roles=roles), colors, name)
            self.assertEqual(CUSTOM_DEFAULT[automaton], next(iter(palettes.values())))
        self.assertEqual(palette_names("brians-brain"), ("electric", "flame", "neon", "custom"))
        self.assertEqual(palette_names("cyclic"), ("rainbow", "ocean", "sunset", "custom"))

    def test_custom_palettes_are_checked_with_the_automaton_roles(self) -> None:
        cyclic = {"stop1": "#000001", "stop2": "#000002", "stop3": "#000003", "stop4": "#000004"}
        validate_document({"patterns": [], "palettes": {"cyclic": cyclic, "brians-brain": BUILTIN["brians-brain"]["neon"]}})
        with self.assertRaisesRegex(ValueError, "stop1"):
            validate_document({"patterns": [], "palettes": {"cyclic": BUILTIN["life"]["white"]}})
        with self.assertRaisesRegex(ValueError, "firing"):
            validate_document({"patterns": [], "palettes": {"brians-brain": BUILTIN["life"]["white"]}})

    def test_cyclic_colors_sample_the_loop_of_stops(self) -> None:
        stops = resolve("cyclic", "rainbow")
        four = cyclic_colors(stops, 4)
        self.assertEqual(four, [stops["stop1"], stops["stop2"], stops["stop3"], stops["stop4"]])
        eight = cyclic_colors(stops, 8)
        self.assertEqual(eight[0::2], four)
        # Between stop 4 and stop 1: the loop closes.
        red, violet = parse_hex("#ff0000"), parse_hex("#a000ff")
        self.assertEqual(eight[7], tuple(round(v + (r - v) * 0.5) for v, r in zip(violet, red)))
        self.assertEqual(len(set(cyclic_colors(stops, 16))), 16)

    def test_render_plans(self) -> None:
        brain = resolve("brians-brain", "electric")
        background, table, ages = render_plan("brians-brain", brain, False, 3)
        self.assertEqual((background, table, ages), (brain["dead"], [None, brain["firing"], brain["dying"]], False))
        background, table, ages = render_plan("brians-brain", brain, True, 3)
        self.assertTrue(ages)
        self.assertEqual((table[ALIVE_BASE], table[ALIVE_BASE + 1], table[1]), (brain["firing"], brain["dying"], brain["trail"]))
        self.assertIsNone(table[ALIVE_BASE + 2])
        cyclic = resolve("cyclic", "sunset")
        for age_mode in (False, True):
            background, table, ages = render_plan("cyclic", cyclic, age_mode, 6)
            colors = cyclic_colors(cyclic, 6)
            self.assertEqual((background, table, ages), (colors[0], [None, *colors[1:]], False))

    def test_runners_draw_each_automaton(self) -> None:
        runner = make_runner("--automaton", "cyclic", "--palette", "rainbow", "--cyclic-colors", "6", "--seed", "3")
        runner.show_current()
        canvas = runner.swaps[-1]
        colors = cyclic_colors(resolve("cyclic", "rainbow"), 6)
        self.assertEqual(canvas.fill, colors[0])
        self.assertEqual(canvas.colors, set(colors[1:]))
        self.assertEqual(len(canvas.lit), int(np.count_nonzero(runner.board)))
        # Age mode is reported as set but a cyclic run draws plain.
        runner.set_palette("ocean", True)
        self.assertTrue(runner.age_mode)
        runner.show_current()
        self.assertEqual(runner.swaps[-1].colors, set(cyclic_colors(resolve("cyclic", "ocean"), 6)[1:]))

        brain = make_runner("--automaton", "brians-brain", "--palette", "flame", "--age-mode", "--seed", "3")
        for _ in range(3):
            brain.tick()
        flame = resolve("brians-brain", "flame")
        self.assertIn(flame["firing"], brain.swaps[-1].colors)
        self.assertIn(flame["trail"], brain.swaps[-1].colors)

    def test_set_palette_refuses_another_automaton_palette_and_roles(self) -> None:
        runner = make_runner("--automaton", "brians-brain", "--palette", "electric", "--seed", "3")
        live = LiveControl(runner, run_id="7")
        with self.assertRaisesRegex(Exception, "unknown palette"):
            live.apply("command", action("set_palette", {"palette": "white", "age_mode": False}))
        with self.assertRaisesRegex(Exception, "firing"):
            live.apply("command", action("set_palette", {"palette": "custom", "age_mode": False, "colors": BUILTIN["life"]["white"]}))
        state = live.apply("command", action("set_palette", {"palette": "custom", "age_mode": True, "colors": BUILTIN["brians-brain"]["neon"]}))["state"]
        self.assertEqual((state["palette"], state["age_mode"]), ("custom", True))


class SnapshotTests(unittest.TestCase):
    """C8: the run reports its automaton and states (D-035)."""

    def test_snapshot_names_the_automaton_and_states(self) -> None:
        for argv, expected in (
            (("--seed", "1"), ("life", 2, "B3/S23")),
            (("--automaton", "brians-brain", "--palette", "neon", "--seed", "1"), ("brians-brain", 3, "B2/S/C3")),
            (("--automaton", "cyclic", "--palette", "ocean", "--cyclic-colors", "7", "--seed", "1"), ("cyclic", 7, "R1/T1/C7/NN")),
        ):
            with self.subTest(argv=argv):
                state = LiveControl(make_runner(*argv), run_id="1").snapshot()["state"]
                self.assertEqual((state["automaton"], state["states"], state["rule"]), expected)


class DirectRunTests(unittest.TestCase):
    def test_the_default_palette_falls_back_to_the_automaton_first(self) -> None:
        self.assertEqual(ca_main.PALETTE_DEFAULT, "white")
        for automaton, expected in (("life", "white"), ("brians-brain", "electric"), ("cyclic", "rainbow")):
            args = parse("--automaton", automaton)
            ca_main.default_palette(args)
            self.assertEqual(args.palette, expected, automaton)
        # Only the default moves; an explicit mismatch is still refused later.
        args = parse("--automaton", "cyclic", "--palette", "neon")
        ca_main.default_palette(args)
        self.assertEqual(args.palette, "neon")


if __name__ == "__main__":
    unittest.main()
