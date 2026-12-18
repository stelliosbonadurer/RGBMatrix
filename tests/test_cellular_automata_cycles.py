"""Random starts restart with a new seed when the board loops or empties (cycles.py)."""

from __future__ import annotations

import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.cycles import MAX_PERIOD, CycleWatch, next_seed
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.rules import BrainRule, ElementaryRule, parse_rule

from tests.test_cellular_automata_main import FakeCanvas, parse


def frames(period: int, count: int) -> list[np.ndarray]:
    """``count`` boards cycling through ``period`` distinct ones."""
    boards = []
    for index in range(count):
        board = np.zeros((8, 8), dtype=np.uint8)
        board.flat[index % period] = 1
        boards.append(board)
    return boards


def spaceship() -> np.ndarray:
    """A Brian's Brain spaceship heading up: it crosses the wrapping 64 rows in 64 generations."""
    board = np.zeros((64, 64), dtype=np.uint8)
    board[30, 20:22] = 1  # firing
    board[31, 20:22] = 2  # dying
    return board


def runner_for(engine: Engine, seed: int | None, reseed=None, log=None) -> ca_main.Runner:
    return ca_main.Runner(engine, FakeCanvas(), lambda canvas: canvas, log=log or (lambda _: None),
                          palette="electric" if engine.rule.automaton == "brians-brain" else "white",
                          reseed=reseed, seed=seed)


class CycleWatchTests(unittest.TestCase):
    def test_a_loop_is_reported_once_it_has_played_three_times(self) -> None:
        for period in (2, 5, 64):
            watch = CycleWatch()
            results = [watch.notice(board) for board in frames(period, 3 * period + 2)]
            first = next(index for index, result in enumerate(results) if result is not None)
            self.assertEqual(first, 3 * period - 1, period)
            self.assertEqual(results[first], period)

    def test_loops_longer_than_the_window_are_not_reported(self) -> None:
        watch = CycleWatch(max_period=10)
        self.assertTrue(all(watch.notice(board) is None for board in frames(11, 60)))
        self.assertEqual(MAX_PERIOD * 3 <= 1000, True)

    def test_a_break_in_the_loop_starts_the_count_again(self) -> None:
        watch = CycleWatch()
        boards = frames(4, 10)
        boards.append(np.full((8, 8), 7, dtype=np.uint8))
        boards += frames(4, 14)
        results = [watch.notice(board) for board in boards]
        reported = [index for index, result in enumerate(results) if result]
        # Ten looping boards, the break, then the loop must play three whole times again.
        self.assertEqual((reported[0], results[reported[0]]), (11 + 3 * 4 - 1, 4))

    def test_reset_forgets_the_loop(self) -> None:
        watch = CycleWatch()
        boards = frames(3, 20)
        for board in boards[:8]:
            watch.notice(board)
        watch.reset()
        self.assertTrue(all(watch.notice(board) is None for board in boards[:8]))

    def test_ants_are_part_of_the_board(self) -> None:
        watch = CycleWatch()
        board = np.zeros((8, 8), dtype=np.uint8)
        ants = [np.array([[x, 0, 1]], dtype=np.int16) for x in range(5)]
        self.assertTrue(all(watch.notice(board, ants[index % 5]) is None for index in range(14)))
        self.assertEqual(watch.notice(board, ants[14 % 5]), 5)

    def test_next_seed_is_fixed_by_the_first_seed(self) -> None:
        seeds = [next_seed(7, restart) for restart in (1, 2, 3)]
        self.assertEqual(seeds, [next_seed(7, restart) for restart in (1, 2, 3)])
        self.assertEqual(len(set(seeds)), 3)
        self.assertNotEqual(next_seed(8, 1), seeds[0])
        self.assertTrue(all(0 <= seed < 2**32 for seed in seeds))


class RunnerRestartTests(unittest.TestCase):
    def test_a_looping_random_run_restarts_with_the_next_seed(self) -> None:
        engine = Engine(BrainRule(), spaceship())
        reseeds, logs = [], []

        def reseed(seed: int):
            reseeds.append(seed)
            board = np.zeros((64, 64), dtype=np.uint8)
            board[5, 5] = 1
            return board, [], f"random seed {seed}"

        runner = runner_for(engine, 5, reseed, logs.append)
        # Generations 0 to 190; generation 191 completes the third lap.
        for _ in range(3 * 64 - 2):
            runner.tick()
        self.assertEqual(runner.restarts, 0)
        runner.tick()
        self.assertEqual((runner.restarts, reseeds, runner.seed), (1, [next_seed(5, 1)], next_seed(5, 1)))
        self.assertIn("Loop of 64 generations", logs[-1])
        self.assertIn(f"random seed {next_seed(5, 1)}", logs[-1])
        self.assertFalse(runner.held)
        self.assertEqual(int(np.count_nonzero(engine.board)), 1)
        # The loop that ended stays in history.
        runner.pause()
        self.assertTrue(runner.step_back())
        self.assertEqual(int(np.count_nonzero(engine.board)), 4)

    def test_an_empty_random_board_restarts_and_a_still_one_holds(self) -> None:
        lone = np.zeros((64, 64), dtype=np.uint8)
        lone[3, 3] = 1
        logs = []
        engine = Engine(BrainRule(), lone)
        runner = runner_for(engine, 1, lambda seed: (spaceship(), [], f"seed {seed}"), logs.append)
        for _ in range(4):
            runner.tick()
        self.assertEqual(runner.restarts, 1)
        self.assertFalse(runner.held)
        self.assertIn("Empty board", logs[-1])
        # A non-empty still board (a Life block) holds as before.
        block = np.zeros((64, 64), dtype=np.uint8)
        block[10:12, 10:12] = 1
        runner = runner_for(Engine(parse_rule("B3/S23"), block), 1, lambda seed: (block, [], "x"))
        runner.tick()
        self.assertEqual((runner.held, runner.reason, runner.restarts), (True, "still", 0))

    def test_a_run_without_a_random_start_never_restarts(self) -> None:
        runner = runner_for(Engine(BrainRule(), spaceship()), None)
        for _ in range(400):
            runner.tick()
        self.assertEqual((runner.restarts, runner.seed, runner.held), (0, None, False))
        lone = np.zeros((64, 64), dtype=np.uint8)
        lone[3, 3] = 1
        runner = runner_for(Engine(BrainRule(), lone), None)
        for _ in range(4):
            runner.tick()
        self.assertEqual((runner.held, runner.reason), (True, "still"))

    def test_a_step_back_or_edit_starts_the_count_again(self) -> None:
        engine = Engine(BrainRule(), spaceship())
        runner = runner_for(engine, 5, lambda seed: (spaceship(), [], "x"))
        for _ in range(3 * 64 - 2):
            runner.tick()
        runner.pause()
        runner.step_back()
        runner.play()
        runner.tick()
        self.assertEqual(runner.restarts, 0)

    def test_restart_replaces_a_whole_elementary_board(self) -> None:
        board = np.zeros((64, 64), dtype=np.uint8)
        board[-1, 32] = 1
        engine = Engine(ElementaryRule(90), board)
        for _ in range(5):
            engine.step()
        fresh = np.zeros((64, 64), dtype=np.uint8)
        fresh[-1, ::3] = 1
        engine.restart(fresh)
        self.assertTrue(np.array_equal(engine.board, fresh))
        self.assertEqual(engine.generation, 6)
        self.assertFalse(engine.edited)
        self.assertTrue(engine.step_back())


class ReseedTests(unittest.TestCase):
    def test_random_starts_restart_except_cyclic(self) -> None:
        for automaton in ("life", "brians-brain", "langtons-ant", "elementary"):
            self.assertIsNotNone(ca_main.restart_reseed(parse("--automaton", automaton), 64, 64), automaton)
        self.assertIsNone(ca_main.restart_reseed(parse("--automaton", "cyclic"), 64, 64))
        self.assertIsNone(ca_main.restart_reseed(parse("--start", "library"), 64, 64))
        self.assertIsNone(ca_main.restart_reseed(parse("--automaton", "elementary", "--start", "one-cell"), 64, 64))

    def test_reseed_matches_a_launch_with_that_seed(self) -> None:
        for argv in (("--automaton", "brians-brain"), ("--automaton", "langtons-ant", "--ant-count", "3"),
                     ("--automaton", "elementary"), ("--automaton", "cyclic"), ()):
            args = parse("--seed", "1", *argv)
            board, ants, label = ca_main.random_reseed(args, 64, 64)(77)
            plan = ca_main.resolve_start(parse("--seed", "77", *argv), 64, 64)
            self.assertTrue(np.array_equal(board, plan.board), argv)
            self.assertEqual((ants, label), (plan.ants, plan.source))
            self.assertIn("77", label)


if __name__ == "__main__":
    unittest.main()
