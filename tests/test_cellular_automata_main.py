"""Cellular automata entry point: arguments, rule choice, hold, pacing, timing, launcher."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import launch_rgbmatrix
from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.render import PALETTES
from my_programs.cellular_automata.timing import TimingRecorder
from matrix_controller.registry import build_default_registry
from matrix_controller.schema import ValidationError


class FakeCanvas:
    def __init__(self) -> None:
        self.lit: set[tuple[int, int]] = set()
        self.colors: set[tuple[int, int, int]] = set()
        self.clears = 0
        self.fill: tuple[int, int, int] | None = None

    def Clear(self) -> None:
        self.clears += 1
        self.lit.clear()
        self.fill = None

    def Fill(self, red: int, green: int, blue: int) -> None:
        self.lit.clear()
        self.fill = (red, green, blue)

    def SetPixel(self, x: int, y: int, red: int, green: int, blue: int) -> None:
        self.lit.add((x, y))
        self.colors.add((red, green, blue))


class FakeClock:
    def __init__(self, step: float = 0.001) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def parse(*argv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    ca_main.add_arguments(parser)
    return parser.parse_args(list(argv))


class ArgumentTests(unittest.TestCase):
    def test_defaults_match_d012(self) -> None:
        args = parse()
        self.assertEqual(
            (args.speed, args.density, args.seed, args.rule, args.start, args.palette),
            (10, 30, None, "pattern", "random", "white"),
        )

    def test_out_of_range_values_are_rejected(self) -> None:
        for argv in (("--speed", "0"), ("--speed", "31"), ("--density", "0"), ("--density", "100"), ("--seed", "-1"), ("--seed", str(2**32)), ("--speed", "fast"),
            ("--rule", "B3/S23"), ("--palette", "pink"), ("--pattern", "nope"), ("--start", "drawn"), ("--saved-pattern", "x" * 41),
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit, msg=argv):
                parse(*argv)
        args = parse("--speed", "30", "--density", "99", "--seed", str(2**32 - 1))
        self.assertEqual((args.speed, args.density, args.seed), (30, 99, 2**32 - 1))


class RuleChoiceTests(unittest.TestCase):
    """D-010, D-014: the pattern's rule unless a preset or custom rule is chosen."""

    def test_pattern_runs_under_its_own_rule(self) -> None:
        plan = ca_main.resolve_start(parse("--start", "library", "--pattern", "classic/glider"), 64, 64)
        self.assertEqual(plan.rule.notation, "B3/S23")
        self.assertEqual(plan.notes, [])
        self.assertEqual(int(plan.board.sum()), 5)

    def test_explicit_rule_overrides_with_a_note(self) -> None:
        plan = ca_main.resolve_start(parse("--start", "library", "--pattern", "classic/glider", "--rule", "highlife"), 64, 64
        )
        self.assertEqual(plan.rule.notation, "B36/S23")
        self.assertEqual(len(plan.notes), 1)
        self.assertIn("overrides the pattern's B3/S23", plan.notes[0])

    def test_explicit_rule_equal_to_the_pattern_adds_no_note(self) -> None:
        plan = ca_main.resolve_start(parse(
                "--start", "library", "--pattern", "classic/glider",
                "--rule", "custom", "--custom-rule", "S23/B3",
            ),
            64,
            64,
        )
        self.assertEqual(plan.notes, [])

    def test_random_start_runs_life_and_records_its_seed(self) -> None:
        plan = ca_main.resolve_start(parse("--seed", "9"), 64, 64)
        self.assertEqual(plan.rule.notation, "B3/S23")
        self.assertEqual(plan.seed, 9)
        self.assertIn("seed 9", plan.source)
        again = ca_main.resolve_start(parse("--seed", "9"), 64, 64)
        self.assertTrue(np.array_equal(plan.board, again.board))

    def test_random_start_takes_a_preset_or_custom_rule(self) -> None:
        self.assertEqual(ca_main.resolve_start(parse("--seed", "1", "--rule", "seeds"), 64, 64).rule.notation, "B2/S")
        custom = parse("--seed", "1", "--rule", "custom", "--custom-rule", "b36/s23")
        self.assertEqual(ca_main.resolve_start(custom, 64, 64).rule.notation, "B36/S23")

    def test_custom_rule_is_ignored_unless_chosen(self) -> None:
        args = parse("--seed", "1", "--rule", "highlife", "--custom-rule", "garbage")
        self.assertEqual(ca_main.resolve_start(args, 64, 64).rule.notation, "B36/S23")

    def test_pattern_without_library_start_is_noted(self) -> None:
        plan = ca_main.resolve_start(parse("--pattern", "classic/diehard", "--seed", "1"), 64, 64)
        self.assertEqual(plan.notes, ["--pattern classic/diehard is ignored without --start library"])
        self.assertIn("random", plan.source)
        self.assertEqual(ca_main.resolve_start(parse("--seed", "1"), 64, 64).notes, [])

    def test_library_start_ignores_density_and_seed(self) -> None:
        one = ca_main.resolve_start(parse("--start", "library", "--seed", "1", "--density", "90"), 64, 64)
        two = ca_main.resolve_start(parse("--start", "library", "--seed", "2"), 64, 64)
        self.assertEqual(one.source, "pattern classic/glider")
        self.assertIsNone(one.seed)
        self.assertTrue(np.array_equal(one.board, two.board))

    def test_missing_seed_is_chosen_and_reported(self) -> None:
        plan = ca_main.resolve_start(parse(), 64, 64)
        self.assertIsInstance(plan.seed, int)
        self.assertIn(f"seed {plan.seed}", plan.source)


class RunnerTests(unittest.TestCase):
    def _runner(self, *argv: str, recorder=None):
        args = parse(*argv)
        plan = ca_main.resolve_start(args, 64, 64)
        engine = ca_main.Engine(plan.rule, plan.board)
        swaps = []
        canvases = [FakeCanvas(), FakeCanvas()]

        def swap(canvas):
            swaps.append(canvas)
            return canvases[len(swaps) % 2]

        messages: list[str] = []
        runner = ca_main.Runner(
            engine, canvases[0], swap, recorder, clock=FakeClock(), log=messages.append,
            palette=args.palette, age_mode=args.age_mode,
        )
        return runner, engine, swaps, messages

    def test_draws_exactly_the_live_cells(self) -> None:
        runner, engine, swaps, _ = self._runner("--seed", "4")
        runner.show_current()
        runner.tick()
        drawn = swaps[-1]
        expected = {(int(x), int(y)) for y, x in np.argwhere(engine.board)}
        self.assertEqual(drawn.lit, expected)
        self.assertEqual(drawn.clears, 1)

    def test_the_overlay_goes_over_every_board(self) -> None:
        runner, engine, swaps, _ = self._runner("--seed", "4")
        runner._overlay = lambda canvas: canvas.SetPixel(99, 99, 1, 2, 3)
        runner.show_current()
        for _ in range(3):
            runner.tick()
            self.assertIn((99, 99), swaps[-1].lit)
            self.assertEqual(len(swaps[-1].lit), int(engine.board.sum()) + 1)

    def test_a_popup_freezes_the_automaton_and_then_it_carries_on(self) -> None:
        runner, engine, swaps, _ = self._runner("--seed", "4")
        clock = types.SimpleNamespace(now=0.0)
        generations = []

        def popup():
            generations.append(engine.generation)
            if 3 <= len(generations) < 8:
                return lambda canvas: (canvas.Clear(), canvas.SetPixel(0, 0, 1, 2, 3))
            return None

        def serve() -> None:  # a page action mid-pop-up must not draw over it
            if len(generations) == 5:
                runner.show_current()

        def sleep(seconds: float) -> None:
            clock.now += seconds

        shown = []
        swap = runner._swap
        runner._swap = lambda canvas: (shown.append(set(canvas.lit)), swap(canvas))[1]
        ca_main.run_paced(runner, 10, clock=lambda: clock.now, sleep=sleep, max_ticks=10, serve=serve, popup=popup)
        self.assertEqual(generations, [0, 1, 2, 2, 2, 2, 2, 2, 3, 4])
        self.assertEqual(shown[2:7], [{(0, 0)}] * 5)
        self.assertEqual(shown[7], shown[1])  # the frozen board is back before it steps

    def test_still_board_holds_the_frame_and_stops_stepping(self) -> None:
        runner, engine, swaps, messages = self._runner("--start", "library", "--pattern", "classic/diehard")
        runner.show_current()
        ticks = 0
        while runner.tick():
            ticks += 1
        self.assertTrue(runner.held)
        self.assertEqual(ticks, 131)
        self.assertEqual(engine.generation, 131)
        self.assertEqual(swaps[-1].lit, set())
        swap_count = len(swaps)
        self.assertFalse(runner.tick())
        self.assertEqual((len(swaps), engine.generation), (swap_count, 131))
        self.assertEqual(messages, ["Still board at generation 131 (empty); holding it."])

    def test_palette_sets_the_live_cell_color(self) -> None:
        for name in ("white", "green", "amber", "ember"):
            with self.subTest(palette=name):
                runner, _engine, swaps, _ = self._runner("--seed", "4", "--palette", name)
                runner.show_current()
                self.assertEqual(swaps[-1].colors, {PALETTES[name]})
        self.assertEqual(PALETTES["white"], (255, 255, 255))

    def test_records_one_sample_per_generation(self) -> None:
        stream = io.StringIO()
        recorder = TimingRecorder(stream)
        runner, _, _, _ = self._runner("--seed", "2", recorder=recorder)
        for _ in range(5):
            runner.tick()
        self.assertEqual(len(recorder), 5)
        summary = recorder.summary()
        self.assertAlmostEqual(summary["update_ms"]["p50"], 1.0)
        self.assertAlmostEqual(summary["total_ms"]["p95"], 3.0)


class PacingTests(unittest.TestCase):
    class _Runner:
        def __init__(self, clock, cost: float, hold_after: int | None = None) -> None:
            self.clock = clock
            self.cost = cost
            self.hold_after = hold_after
            self.ticks = 0

        def tick(self) -> bool:
            if self.hold_after is not None and self.ticks >= self.hold_after:
                return False
            self.ticks += 1
            self.clock.now += self.cost
            return True

    def _clock(self):
        clock = FakeClock(step=0.0)
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock.now += seconds

        return clock, sleeps, sleep

    def test_fast_generations_sleep_to_the_period(self) -> None:
        clock, sleeps, sleep = self._clock()
        runner = self._Runner(clock, cost=0.010)
        ca_main.run_paced(runner, 10, clock=clock, sleep=sleep, max_ticks=10)
        self.assertEqual(runner.ticks, 10)
        self.assertAlmostEqual(clock.now, 1.0)
        self.assertTrue(all(abs(s - 0.09) < 1e-9 for s in sleeps))

    def test_late_generation_does_not_skip_a_period(self) -> None:
        clock, sleeps, sleep = self._clock()
        runner = self._Runner(clock, cost=0.150)
        ca_main.run_paced(runner, 10, clock=clock, sleep=sleep, max_ticks=4)
        self.assertEqual(sleeps, [])
        self.assertAlmostEqual(clock.now, 0.6)

    def test_holding_polls_without_stepping(self) -> None:
        clock, sleeps, sleep = self._clock()
        runner = self._Runner(clock, cost=0.0, hold_after=2)
        ca_main.run_paced(runner, 30, clock=clock, sleep=sleep, max_ticks=5)
        self.assertEqual(runner.ticks, 2)
        self.assertEqual(sleeps[-3:], [ca_main.HOLD_POLL_SECONDS] * 3)


class TimingRecorderTests(unittest.TestCase):
    def test_summary_and_json_document(self) -> None:
        stream = io.StringIO()
        recorder = TimingRecorder(stream, capacity=3, settle_seconds=1.0)
        for index in range(4):
            recorder.record(float(index), 0.002, 0.004 * (index + 1), 0.001, 100 + index)
        summary = recorder.finish({"program": "test"})
        document = json.loads(stream.getvalue())
        self.assertEqual(document["meta"], {"program": "test"})
        self.assertEqual(summary["generations"], 3)
        self.assertEqual(summary["dropped"], 1)
        self.assertAlmostEqual(summary["draw_ms"]["max"], 12.0)
        self.assertAlmostEqual(summary["total_ms"]["p50"], 11.0)
        self.assertEqual(summary["live_cells"], {"min": 100, "max": 102})
        # Stamps 0, 1, 2 with a 1 s settle keep 1 and 2: one interval of 1 s.
        self.assertAlmostEqual(summary["generations_per_second"], 1.0)
        self.assertEqual(len(document["samples"]["draw"]), 3)

    def test_empty_summary(self) -> None:
        summary = TimingRecorder(io.StringIO()).summary()
        self.assertEqual(summary["generations"], 0)
        self.assertIsNone(summary["total_ms"]["p95"])
        self.assertIsNone(summary["generations_per_second"])


class ControllerArgvTests(unittest.TestCase):
    """A2: the argv the controller builds parses here into the page's choices."""

    def _parse_controller_argv(self, values: dict) -> argparse.Namespace:
        definition = build_default_registry().get("cellular_automata")
        matrix = {parameter.name: parameter.default for parameter in definition.matrix_parameters}
        argv = definition.build_argv("/fixed/python", values, matrix_values=matrix)
        self.assertEqual(argv[1], str(Path(ca_main.__file__).resolve()))
        app = ca_main.NativeMatrixApp()
        ca_main.add_arguments(app.parser)
        return app.parser.parse_args(argv[2:])

    def test_defaults_launch_life_from_seed_zero(self) -> None:
        args = self._parse_controller_argv({})
        plan = ca_main.resolve_start(args, 64, 64)
        self.assertEqual((plan.rule.notation, plan.seed, args.speed, args.palette), ("B3/S23", 0, 10, "white"))
        self.assertTrue(np.array_equal(plan.board, ca_main.random_board(64, 64, 30, 0)))

    def test_custom_setup_round_trips(self) -> None:
        args = self._parse_controller_argv({
            "start": "library", "pattern": "classic/gosper-gun", "rule": "custom",
            "custom_rule": "B36/S23", "speed": 30, "palette": "amber", "seed": 2**32 - 1,
        })
        plan = ca_main.resolve_start(args, 64, 64)
        self.assertEqual(plan.rule.notation, "B36/S23")
        self.assertEqual(plan.source, "pattern classic/gosper-gun")
        self.assertEqual((args.speed, args.palette, args.seed), (30, "amber", 2**32 - 1))
        self.assertEqual(int(plan.board.sum()), 36)

    def test_random_setup_round_trips(self) -> None:
        args = self._parse_controller_argv({"rule": "maze", "density": 55, "seed": 123, "palette": "green"})
        plan = ca_main.resolve_start(args, 64, 64)
        self.assertEqual((plan.rule.notation, plan.seed), ("B3/S12345", 123))
        self.assertTrue(np.array_equal(plan.board, ca_main.random_board(64, 64, 55, 123)))

    def test_bad_custom_rule_is_refused_before_launch(self) -> None:
        definition = build_default_registry().get("cellular_automata")
        with self.assertRaisesRegex(ValidationError, "custom_rule.*B9/S23"):
            definition.validate_parameters({"rule": "custom", "custom_rule": "B9/S23"})
        # Hidden but still passed, so it is checked whatever the rule is: a value
        # like "-3/23" would otherwise make this parser exit after an accepted launch.
        for rule in ("life", "pattern"):
            with self.subTest(rule=rule), self.assertRaisesRegex(ValidationError, "custom_rule"):
                definition.validate_parameters({"rule": rule, "custom_rule": "-3/23"})

    def test_every_accepted_custom_rule_parses_here(self) -> None:
        for text in ("B36/S23", "S23/B3", "23/3", "B2/S", "/", "life"):
            with self.subTest(text=text):
                args = self._parse_controller_argv({"rule": "highlife", "custom_rule": text})
                self.assertEqual(args.custom_rule, text)


class MainTests(unittest.TestCase):
    def test_the_network_is_watched_only_when_asked(self) -> None:
        for extra, expected in (([], 0), (["--scan-network", "--time-zone", "America/Denver"], 1)):
            with patch.object(sys, "argv", ["main.py", "--seed", "1", *extra]), patch.object(
                ca_main.NativeMatrixApp, "initialize_matrix", return_value=False
            ), patch.object(ca_main, "load_fonts"), patch.object(
                ca_main, "BackgroundWatch"
            ) as watch, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ca_main.main(), 1)
            self.assertEqual(watch.call_count, expected)
        self.assertEqual(watch.call_args.kwargs, {
            "interval": 60, "popup_seconds": 5, "forget_minutes": 10, "time_zone": "America/Denver"})

    def test_list_patterns_prints_every_id_without_the_matrix(self) -> None:
        out = io.StringIO()
        with patch.object(sys, "argv", ["main.py", "--list-patterns"]), contextlib.redirect_stdout(out):
            self.assertEqual(ca_main.main(), 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 42)
        self.assertTrue(lines[2].startswith("classic/gosper-gun  (36x9, B3/S23)"))

    def test_timing_file_is_opened_before_the_matrix_starts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            timing = Path(tmp) / "timing.json"
            seen = []

            def initialize(_app) -> bool:
                seen.append(timing.exists())
                return False

            argv = ["main.py", "--seed", "1", "--timing-out", str(timing)]
            with patch.object(sys, "argv", argv), patch.object(
                ca_main.NativeMatrixApp, "initialize_matrix", initialize
            ), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ca_main.main(), 1)
        self.assertEqual(seen, [True])

    def test_bad_rule_or_pattern_fails_before_the_matrix(self) -> None:
        for extra in (["--rule", "custom", "--custom-rule", "B9/S23"], ["--start", "library", "--pattern", "nope"]):
            with patch.object(sys, "argv", ["main.py", *extra]), patch.object(
                ca_main.NativeMatrixApp, "initialize_matrix", side_effect=AssertionError
            ), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                ca_main.main()


class LegacyBaselineTests(unittest.TestCase):
    def test_run_baseline_records_one_sample_per_generation(self) -> None:
        fake_rgbmatrix = types.ModuleType("rgbmatrix")
        fake_rgbmatrix.graphics = object()
        with patch.dict(sys.modules, {"rgbmatrix": fake_rgbmatrix}):
            from my_programs.cellular_automata import legacy_baseline

            legacy = legacy_baseline.load_legacy_module()

        class FakeMatrix:
            swaps = 0

            def SwapOnVSync(self, canvas):
                self.swaps += 1
                return canvas

        matrix = FakeMatrix()
        canvas = FakeCanvas()
        recorder = TimingRecorder(io.StringIO())
        start = [[0] * 8 for _ in range(8)]
        for x in (2, 3, 4):
            start[3][x] = 1
        grid = legacy_baseline.run_baseline(legacy, matrix, canvas, start, 3, recorder, clock=FakeClock())
        self.assertEqual(len(recorder), 3)
        self.assertEqual(matrix.swaps, 3)
        self.assertEqual(sum(map(sum, grid)), 3)
        self.assertEqual(canvas.clears, 3)


class LauncherTests(unittest.TestCase):
    def test_launcher_lists_the_entry_points_and_the_moved_legacy_script(self) -> None:
        aliases = {program.alias for program in launch_rgbmatrix.discover_programs()}
        self.assertIn("my_programs.cellular_automata.main", aliases)
        self.assertIn("my_programs.cellular_automata.legacy_baseline", aliases)
        self.assertIn("my_programs.legacy_scripts.gameoflife", aliases)
        self.assertNotIn("my_programs.gameoflife", aliases)


if __name__ == "__main__":
    unittest.main()
