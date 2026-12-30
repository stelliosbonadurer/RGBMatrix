"""Cellular automata M5: palettes, custom colors, age mode (D-027, D-028).

B1 to B4 of the editor-and-palettes plan. The page side is
tests/js/cellular_automata_editor.test.mjs; the JS copy of the palettes is pinned
by tests/test_web_pages.py.
"""

from __future__ import annotations

import json
import tracemalloc
import unittest

import numpy as np

from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import PROGRAM_CONFIG_ENVIRONMENT, RuntimeControlError
from matrix_controller.schema import ValidationError
from matrix_controller.web_service import MAX_RUNTIME_CHANGES, _bounded_runtime_value
from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import custom_palette, validate_document
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.live import LiveControl
from my_programs.cellular_automata.palettes import (
    AGE_SPAN,
    ALIVE_BASE,
    BUILTIN,
    CUSTOM_DEFAULT,
    ROLES,
    TRAIL_GENERATIONS,
    check_palette,
    color_table,
    parse_hex,
    resolve,
)
from my_programs.cellular_automata.render import draw_cells, plain_table
from my_programs.cellular_automata.rules import parse_rule
from my_programs.cellular_automata.library import random_board
from tests.test_cellular_automata_live import action, make_runner
from tests.test_cellular_automata_main import FakeCanvas, parse

LIFE = parse_rule("B3/S23")
CUSTOM = {"dead": "#101010", "alive": "#ff0000", "newborn": "#00ff00", "old": "#0000ff", "trail": "#202020"}


def blinker() -> np.ndarray:
    board = np.zeros((8, 8), dtype=np.uint8)
    board[3, 2:5] = 1
    return board


class PaletteTests(unittest.TestCase):
    def test_builtin_palettes_give_every_role_and_keep_the_m1_alive_colors(self) -> None:
        for name, colors in BUILTIN["life"].items():
            self.assertEqual(check_palette(colors), colors, name)
        self.assertEqual(BUILTIN["life"]["white"]["alive"], "#ffffff")
        self.assertEqual(BUILTIN["life"]["green"]["alive"], "#00ff40")
        self.assertEqual(BUILTIN["life"]["amber"]["alive"], "#ff9600")
        self.assertEqual(CUSTOM_DEFAULT["life"], BUILTIN["life"]["white"])

    def test_check_palette_wants_exactly_the_roles_in_lowercase_hex(self) -> None:
        for bad in (
            None, [], {}, {**CUSTOM, "extra": "#000000"},
            {role: CUSTOM[role] for role in ROLES[:-1]},
            {**CUSTOM, "alive": "#FF0000"}, {**CUSTOM, "alive": "ff0000"},
            {**CUSTOM, "alive": "#ff00"}, {**CUSTOM, "alive": 16711680},
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                check_palette(bad)

    def test_resolve_names_and_custom(self) -> None:
        self.assertEqual(resolve("life", "amber")["alive"], (255, 150, 0))
        self.assertEqual(resolve("life", "custom")["old"], parse_hex(CUSTOM_DEFAULT["life"]["old"]))
        self.assertEqual(resolve("life", "custom", CUSTOM)["dead"], (16, 16, 16))
        with self.assertRaisesRegex(ValueError, "unknown palette"):
            resolve("life", "purple")

    def test_plain_table_lights_alive_only(self) -> None:
        table = color_table(resolve("life", "green"), False)
        self.assertEqual(len(table), 256)
        self.assertTrue(all(table[value] is None for value in range(ALIVE_BASE)))
        self.assertEqual(set(table[ALIVE_BASE:]), {(0, 255, 64)})

    def test_age_table_blends_newborn_to_old_and_fades_trails(self) -> None:
        colors = resolve("life", "custom", CUSTOM)
        table = color_table(colors, True)
        self.assertEqual(table[ALIVE_BASE], colors["newborn"])
        self.assertEqual(table[ALIVE_BASE + AGE_SPAN - 1], colors["old"])
        self.assertEqual(table[255], colors["old"])
        middle = table[ALIVE_BASE + AGE_SPAN // 2]
        self.assertTrue(0 < middle[1] < 255 and 0 < middle[2] < 255, middle)
        self.assertEqual(table[1], colors["trail"])
        trail = [table[since] for since in range(1, TRAIL_GENERATIONS + 1)]
        brightness = [sum(color) for color in trail]
        self.assertEqual(brightness, sorted(brightness, reverse=True))
        self.assertIsNone(table[0])

    def test_a_trail_that_reaches_the_background_is_not_drawn(self) -> None:
        colors = resolve("life", "white")
        colors["trail"] = colors["dead"]
        table = color_table(colors, True)
        self.assertTrue(all(table[since] is None for since in range(TRAIL_GENERATIONS + 1)))

    def test_draw_cells_fills_a_colored_background(self) -> None:
        canvas = FakeCanvas()
        board = blinker()
        self.assertEqual(draw_cells(canvas, board, plain_table((1, 2, 3)), (9, 9, 9)), 3)
        self.assertEqual(canvas.fill, (9, 9, 9))
        self.assertEqual(canvas.clears, 0)
        self.assertEqual(draw_cells(canvas, board, plain_table((1, 2, 3))), 3)
        self.assertEqual(canvas.clears, 1)


class AgeTests(unittest.TestCase):
    def test_reset_marks_live_cells_newborn(self) -> None:
        engine = Engine(LIFE, blinker())
        self.assertEqual(set(np.unique(engine.ages)), {0, ALIVE_BASE})
        np.testing.assert_array_equal(engine.ages != 0, engine.board != 0)

    def test_ages_count_generations_and_trails_fade(self) -> None:
        engine = Engine(LIFE, blinker())
        engine.step()
        # The blinker turns: the middle survives, the ends die, two cells are born.
        self.assertEqual(engine.ages[3, 3], ALIVE_BASE + 1)
        self.assertEqual(engine.ages[2, 3], ALIVE_BASE)
        self.assertEqual(engine.ages[3, 2], 1)
        engine.step()
        self.assertEqual(engine.ages[3, 3], ALIVE_BASE + 2)
        self.assertEqual(engine.ages[3, 2], ALIVE_BASE)
        self.assertEqual(engine.ages[2, 3], 1)
        still = np.zeros((8, 8), dtype=np.uint8)
        still[0, 0] = 1  # a lone cell dies, then its trail fades out
        engine = Engine(LIFE, still)
        seen = []
        for _ in range(TRAIL_GENERATIONS + 2):
            engine.step()
            seen.append(int(engine.ages[0, 0]))
        self.assertEqual(seen, [1, 2, 3, 4, 0, 0])

    def test_age_caps_at_255(self) -> None:
        block = np.zeros((6, 6), dtype=np.uint8)
        block[2:4, 2:4] = 1
        engine = Engine(LIFE, block, history_capacity=4)
        for _ in range(300):
            engine.step()
        self.assertEqual(int(engine.ages[2, 2]), 255)

    def test_step_back_shows_the_older_ages(self) -> None:
        engine = Engine(LIFE, blinker())
        engine.step()
        before = engine.ages.copy()
        engine.step()
        self.assertTrue(engine.step_back())
        np.testing.assert_array_equal(engine.ages, before)

    def test_an_edit_keeps_ages_and_makes_drawn_cells_newborn(self) -> None:
        engine = Engine(LIFE, blinker())
        engine.step()
        engine.step()
        board = engine.board.copy()
        board[0, 0] = 1  # drawn
        board[3, 3] = 0  # erased: the oldest cell
        self.assertTrue(engine.edit(board))
        self.assertEqual(engine.ages[0, 0], ALIVE_BASE)
        self.assertEqual(engine.ages[3, 3], 1)
        self.assertEqual(engine.ages[3, 2], ALIVE_BASE)  # unchanged, not one older

    def test_step_with_ages_allocates_no_arrays(self) -> None:
        engine = Engine(LIFE, random_board(64, 64, 30, seed=5))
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


class RunnerPaletteTests(unittest.TestCase):
    def test_age_mode_draws_trails_and_plain_mode_does_not(self) -> None:
        runner, _ = make_runner("--start", "library", "--pattern", "classic/glider", "--age-mode")
        runner.tick()
        self.assertTrue(runner.age_mode)
        self.assertEqual(len(runner.swaps[-1].lit), 7)  # five alive and two trails
        runner.set_palette("white", False)
        runner.tick()
        self.assertEqual(len(runner.swaps[-1].lit), 5)

    def test_set_palette_while_held_redraws_at_once(self) -> None:
        runner, _ = make_runner("--seed", "3")
        runner.tick()
        runner.pause()
        swaps = len(runner.swaps)
        runner.set_palette("amber", False)
        self.assertEqual(len(runner.swaps), swaps + 1)
        self.assertEqual(runner.swaps[-1].colors, {(255, 150, 0)})
        self.assertEqual(runner.generation, 1)

    def test_set_palette_while_playing_waits_for_the_next_tick(self) -> None:
        runner, _ = make_runner("--seed", "3")
        runner.tick()
        swaps = len(runner.swaps)
        runner.set_palette("green", True)
        self.assertEqual(len(runner.swaps), swaps)
        self.assertEqual((runner.palette, runner.age_mode), ("green", True))

    def test_unknown_palette_changes_nothing(self) -> None:
        runner, _ = make_runner("--seed", "3", "--palette", "amber")
        with self.assertRaises(ValueError):
            runner.set_palette("purple", True)
        self.assertEqual((runner.palette, runner.age_mode), ("amber", False))
        with self.assertRaises(ValueError):
            runner.set_palette("custom", False, {"alive": "#ffffff"})
        self.assertEqual(runner.palette, "amber")

    def test_custom_colors_and_background(self) -> None:
        runner, _ = make_runner("--seed", "3")
        runner.set_palette("custom", False, CUSTOM)
        runner.tick()
        canvas = runner.swaps[-1]
        self.assertEqual(canvas.fill, (16, 16, 16))
        self.assertEqual(canvas.colors, {(255, 0, 0)})
        self.assertEqual(runner.custom, CUSTOM)


class LivePaletteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner, _ = make_runner("--seed", "4")
        self.live = LiveControl(self.runner, run_id="7")

    def set_palette(self, args: dict) -> dict:
        return self.live.apply("command", action("set_palette", args))["state"]

    def refused(self, args: dict) -> RuntimeControlError:
        with self.assertRaises(RuntimeControlError) as caught:
            self.live.apply("command", action("set_palette", args))
        return caught.exception

    def test_set_palette_works_while_playing_and_paused(self) -> None:
        state = self.set_palette({"palette": "ember", "age_mode": True})
        self.assertEqual((state["palette"], state["age_mode"], state["paused"]), ("ember", True, False))
        self.live.apply("command", action("pause"))
        state = self.set_palette({"palette": "white", "age_mode": False})
        self.assertEqual((state["palette"], state["age_mode"], state["paused"]), ("white", False, True))

    def test_set_palette_with_custom_colors(self) -> None:
        state = self.set_palette({"palette": "custom", "age_mode": False, "colors": CUSTOM})
        self.assertEqual(state["palette"], "custom")
        self.assertEqual(self.runner.custom, CUSTOM)

    def test_set_palette_refuses_bad_values(self) -> None:
        for args in (
            {}, {"palette": "white"}, {"palette": "white", "age_mode": 1},
            {"palette": 3, "age_mode": False},
        ):
            self.assertEqual(self.refused(args).code, "invalid_value", args)
        self.assertEqual(self.refused({"palette": "purple", "age_mode": False}).path, "palette")
        self.assertEqual(
            self.refused({"palette": "white", "age_mode": False, "colors": CUSTOM}).path, "colors"
        )
        self.assertEqual(
            self.refused({"palette": "custom", "age_mode": False, "colors": {"alive": "#fff"}}).code,
            "invalid_value",
        )
        self.assertEqual((self.runner.palette, self.runner.age_mode), ("white", False))

    def test_set_palette_does_not_change_the_revision_or_steps(self) -> None:
        self.runner.tick()
        generation = self.runner.generation
        self.set_palette({"palette": "green", "age_mode": True})
        self.assertEqual(self.runner.generation, generation)
        self.assertEqual(self.live.revision, 0)

    def test_an_edit_still_applies_after_a_palette_change(self) -> None:
        paused = self.live.apply("command", action("pause", {"frame": True}))
        self.set_palette({"palette": "amber", "age_mode": True})
        rows = list(paused["frame"]["rows"])
        rows[0] = ("0" if rows[0][0] == "1" else "1") + rows[0][1:]
        command = action("set_frame", {**paused["frame"], "rows": rows})
        command["command"]["expected_revision"] = paused["revision"]
        reply = self.live.apply("command", command)
        self.assertTrue(reply["state"]["edited"])
        self.assertEqual(reply["state"]["palette"], "amber")

    def test_the_relay_passes_a_custom_palette(self) -> None:
        args = {"palette": "custom", "age_mode": True, "colors": CUSTOM}
        self.assertEqual(_bounded_runtime_value(args, label="args"), args)
        with self.assertRaises(ValidationError):
            _bounded_runtime_value({"colors": {str(n): "#000000" for n in range(MAX_RUNTIME_CHANGES + 1)}}, label="args")


class ConfigPaletteTests(unittest.TestCase):
    def document(self, palettes: object = None) -> dict:
        document: dict = {"patterns": []}
        if palettes is not None:
            document["palettes"] = palettes
        return document

    def test_palettes_are_optional_and_checked(self) -> None:
        validate_document(self.document())
        validate_document(self.document({"life": CUSTOM}))
        for bad in ([], {"life": {"alive": "#ffffff"}}, {"wireworld": CUSTOM}, {"life": {**CUSTOM, "old": "blue"}}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                validate_document(self.document(bad))

    def test_custom_palette_reads_the_saved_one_or_none(self) -> None:
        self.assertEqual(custom_palette(self.document({"life": CUSTOM}), "life"), CUSTOM)
        self.assertIsNone(custom_palette(self.document(), "life"))

    def test_the_controller_refuses_a_bad_saved_palette(self) -> None:
        registry = build_default_registry()
        spec = registry.get("cellular_automata").program_files[0]
        with self.assertRaises(ValidationError):
            spec.validate(self.document({"life": {"alive": "#ffffff"}}))
        spec.validate(self.document({"life": CUSTOM}))

    def test_a_custom_launch_uses_the_saved_colors(self) -> None:
        environ = {PROGRAM_CONFIG_ENVIRONMENT: json.dumps(self.document({"life": CUSTOM}))}
        args = parse("--palette", "custom")
        self.assertEqual(ca_main._saved_custom(args, environ), CUSTOM)

    def test_an_unreadable_config_only_matters_for_custom(self) -> None:
        environ = {PROGRAM_CONFIG_ENVIRONMENT: "{not json"}
        self.assertIsNone(ca_main._saved_custom(parse("--palette", "green"), environ))
        with self.assertRaises(ValueError):
            ca_main._saved_custom(parse("--palette", "custom"), environ)

    def test_age_mode_and_new_palettes_parse(self) -> None:
        args = parse("--palette", "ember", "--age-mode")
        self.assertEqual((args.palette, args.age_mode), ("ember", True))
        self.assertFalse(parse().age_mode)


if __name__ == "__main__":
    unittest.main()
