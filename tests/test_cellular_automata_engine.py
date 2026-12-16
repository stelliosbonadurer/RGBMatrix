"""Cellular automata engine: Life-like rules, wrapping, history, and still boards."""

from __future__ import annotations

import sys
import tracemalloc
import types
import unittest
from unittest.mock import patch

import numpy as np

from my_programs.cellular_automata.engine import LifeEngine
from my_programs.cellular_automata.history import HistoryRing
from my_programs.cellular_automata.library import load_pattern, place_centered, random_board
from my_programs.cellular_automata.rle import parse_rle
from my_programs.cellular_automata.rules import PRESETS, LifeRule, parse_rule

LIFE = parse_rule("life")
HIGHLIFE_REPLICATOR = "x = 5, y = 5, rule = B36/S23\n2b3o$bo2bo$o3bo$o2bo$3o!"


def board_with(rle: str, size: int = 64) -> np.ndarray:
    return place_centered(parse_rle(rle).cells, size, size)


def run(engine: LifeEngine, generations: int) -> None:
    for _ in range(generations):
        engine.step()


class RuleParsingTests(unittest.TestCase):
    def test_presets_parse_to_their_birth_and_survival_sets(self) -> None:
        expected = {
            "life": ({3}, {2, 3}),
            "highlife": ({3, 6}, {2, 3}),
            "day-and-night": ({3, 6, 7, 8}, {3, 4, 6, 7, 8}),
            "seeds": ({2}, set()),
            "maze": ({3}, {1, 2, 3, 4, 5}),
        }
        self.assertEqual(set(PRESETS), set(expected))
        for name, (birth, survive) in expected.items():
            rule = parse_rule(name)
            self.assertEqual((set(rule.birth), set(rule.survive)), (birth, survive), name)

    def test_notations_accept_case_order_and_the_digits_only_form(self) -> None:
        highlife = LifeRule(frozenset({3, 6}), frozenset({2, 3}))
        for text in ("B36/S23", "b36/s23", "S23/B36", "s23/b36", "23/36", " B36 / S23 ", "HighLife"):
            self.assertEqual(parse_rule(text), highlife, text)
        self.assertEqual(parse_rule("B2/S"), LifeRule(frozenset({2}), frozenset()))
        self.assertEqual(highlife.notation, "B36/S23")

    def test_bad_rules_raise_an_error_naming_the_string(self) -> None:
        for text in ("B39/S23", "B33/S23", "B3/S23/B4", "B3S23", "conway", "", "B3/X23"):
            with self.assertRaises(ValueError) as caught:
                parse_rule(text)
            self.assertIn(repr(text), str(caught.exception))

    def test_table_indexes_state_times_nine_plus_neighbors(self) -> None:
        table = LIFE.table()
        self.assertEqual(table.tolist(), [0, 0, 0, 1, 0, 0, 0, 0, 0] + [0, 0, 1, 1, 0, 0, 0, 0, 0])


class LifeBehaviorTests(unittest.TestCase):
    def test_blinker_has_period_two(self) -> None:
        start = board_with("x = 3, y = 1\n3o!")
        engine = LifeEngine(LIFE, start)
        engine.step()
        self.assertFalse(np.array_equal(engine.board, start))
        engine.step()
        self.assertTrue(np.array_equal(engine.board, start))

    def test_glider_wraps_and_returns_to_its_start_after_256_generations(self) -> None:
        start = place_centered(load_pattern("classic/glider").cells, 64, 64)
        engine = LifeEngine(LIFE, start)
        for generation in range(1, 256):
            engine.step()
            self.assertFalse(np.array_equal(engine.board, start), generation)
            self.assertEqual(int(engine.board.sum()), 5)
        engine.step()
        self.assertTrue(np.array_equal(engine.board, start))

    def test_glider_crossing_the_corner_keeps_its_shape(self) -> None:
        start = np.zeros((64, 64), dtype=np.uint8)
        start[61:64, 61:64] = parse_rle("x = 3, y = 3\nbob$2bo$3o!").cells
        engine = LifeEngine(LIFE, start)
        run(engine, 8)
        expected = np.roll(start, (2, 2), axis=(0, 1))
        self.assertTrue(np.array_equal(engine.board, expected))

    def test_seeds_kills_every_live_cell_each_generation(self) -> None:
        start = random_board(64, 64, 10, seed=7)
        engine = LifeEngine(parse_rule("seeds"), start)
        previous = start.copy()
        for _ in range(5):
            engine.step()
            self.assertFalse(np.any(engine.board & previous))
            previous = engine.board.copy()

    def test_highlife_replicator_copies_itself_and_life_does_not(self) -> None:
        start = board_with(HIGHLIFE_REPLICATOR)
        copies = np.roll(start, (-2, -2), axis=(0, 1)) | np.roll(start, (2, 2), axis=(0, 1))
        highlife = LifeEngine(parse_rule("highlife"), start)
        life = LifeEngine(LIFE, start)
        run(highlife, 12)
        run(life, 12)
        self.assertTrue(np.array_equal(highlife.board, copies))
        self.assertFalse(np.array_equal(life.board, copies))

    def test_matches_the_legacy_update_grid_on_a_random_board(self) -> None:
        fake_rgbmatrix = types.ModuleType("rgbmatrix")
        fake_rgbmatrix.graphics = object()
        with patch.dict(sys.modules, {"rgbmatrix": fake_rgbmatrix}):
            from my_programs.cellular_automata.legacy_baseline import load_legacy_module

            legacy = load_legacy_module()
        start = random_board(64, 64, 30, seed=3)
        grid = start.tolist()
        engine = LifeEngine(LIFE, start)
        for generation in range(20):
            grid = legacy.update_grid(None, grid)
            engine.step()
            self.assertEqual(engine.board.tolist(), grid, generation)


class StillBoardTests(unittest.TestCase):
    def test_block_and_empty_boards_are_still_after_one_step(self) -> None:
        for start in (board_with("x = 2, y = 2\n2o$2o!"), np.zeros((64, 64), dtype=np.uint8)):
            self.assertTrue(LifeEngine(LIFE, start).step())

    def test_blinker_is_never_still(self) -> None:
        engine = LifeEngine(LIFE, board_with("x = 3, y = 1\n3o!"))
        self.assertFalse(any(engine.step() for _ in range(50)))

    def test_diehard_dies_at_130_and_is_still_at_131(self) -> None:
        start = place_centered(load_pattern("classic/diehard").cells, 64, 64)
        engine = LifeEngine(LIFE, start)
        still_at = None
        for _ in range(200):
            if engine.step():
                still_at = engine.generation
                break
            if engine.generation == 129:
                self.assertGreater(int(engine.board.sum()), 0)
        self.assertEqual(still_at, 131)
        self.assertEqual(int(engine.board.sum()), 0)


class HistoryTests(unittest.TestCase):
    def test_keeps_exactly_the_last_thousand_and_steps_back_exactly(self) -> None:
        engine = LifeEngine(LIFE, random_board(64, 64, 30, seed=11))
        boards = {0: engine.board.copy()}
        for _ in range(1500):
            engine.step()
            boards[engine.generation] = engine.board.copy()
        self.assertEqual(len(engine.history), 1000)
        self.assertEqual(engine.history.steps_back_available, 999)
        backs = 0
        while engine.step_back():
            backs += 1
            self.assertTrue(np.array_equal(engine.board, boards[engine.generation]))
        self.assertEqual(backs, 999)
        self.assertEqual(engine.generation, 501)
        self.assertFalse(engine.step_back())
        self.assertEqual(engine.generation, 501)

    def test_step_after_step_back_replays_the_stored_generation(self) -> None:
        engine = LifeEngine(LIFE, board_with("x = 3, y = 1\n3o!"), history_capacity=4)
        run(engine, 3)
        third = engine.board.copy()
        engine.step_back()
        engine.step_back()
        engine.step()
        engine.step()
        self.assertEqual(engine.generation, 3)
        self.assertTrue(np.array_equal(engine.board, third))
        self.assertEqual(len(engine.history), 4)

    def test_push_from_the_past_discards_the_later_boards(self) -> None:
        ring = HistoryRing(2, 2, capacity=5)
        ring.reset(np.zeros((2, 2), dtype=np.uint8))
        for value in (1, 2, 3):
            ring.push_slot()[:] = value
        ring.back()
        ring.back()
        ring.push_slot()[:] = 9
        self.assertEqual(len(ring), 3)
        self.assertFalse(ring.can_forward)
        self.assertEqual(int(ring.current[0, 0]), 9)
        self.assertEqual(int(ring.previous[0, 0]), 1)

    def test_capacity_below_two_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            HistoryRing(2, 2, capacity=1)


class HotPathTests(unittest.TestCase):
    def test_step_reuses_its_buffers_and_writes_into_history(self) -> None:
        engine = LifeEngine(LIFE, random_board(64, 64, 30, seed=5), history_capacity=8)
        buffers = (engine._padded, engine._counts, engine._index, engine._changed)
        frames = engine.history.frames
        for _ in range(20):
            engine.step()
            self.assertTrue(np.shares_memory(engine.board, frames))
        self.assertTrue(all(a is b for a, b in zip(buffers, (engine._padded, engine._counts, engine._index, engine._changed))))
        self.assertIs(engine.history.frames, frames)

    def test_step_allocates_no_arrays(self) -> None:
        engine = LifeEngine(LIFE, random_board(64, 64, 30, seed=5))
        engine.step()
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            for _ in range(10):
                engine.step()
            peak = tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()
        # One 64x64 uint8 board is 4 KB (intp: 32 KB); a step's scratch stays under 2 KB.
        self.assertLess(peak, 2048)


class RandomBoardTests(unittest.TestCase):
    def test_same_seed_same_board_and_density_is_close(self) -> None:
        first = random_board(64, 64, 30, seed=42)
        self.assertTrue(np.array_equal(first, random_board(64, 64, 30, seed=42)))
        self.assertFalse(np.array_equal(first, random_board(64, 64, 30, seed=43)))
        self.assertAlmostEqual(float(first.mean()), 0.30, delta=0.03)
        self.assertEqual(first.dtype, np.uint8)


if __name__ == "__main__":
    unittest.main()
