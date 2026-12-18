"""Cellular automata live controls (M3): pause, play, step, auto-pause, transport.

A2-A8 of the live-controls plan. The end-to-end tests run the real control server,
client, and bridge against the run loop on a fake canvas; the panel, the supervisor
process, and HTTP are covered elsewhere or need the Pi.
"""

from __future__ import annotations

import tempfile
import threading
import time
import unittest

import numpy as np

from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.live import LiveControl, start_listener
from matrix_controller.runtime_transport import (
    FrameBoundaryRuntimeBridge,
    RuntimeControlClient,
    RuntimeControlError,
    RuntimeControlServer,
    RuntimeRemoteError,
)
from tests.test_cellular_automata_main import FakeCanvas, parse
from tests.test_runtime_transport import _unix_sockets_are_available


def make_runner(*argv: str, capacity: int | None = None) -> tuple[ca_main.Runner, list[str]]:
    args = parse(*argv)
    plan = ca_main.resolve_start(args, 64, 64)
    if capacity is None:
        engine = ca_main.Engine(plan.rule, plan.board)
    else:
        engine = ca_main.Engine(plan.rule, plan.board, history_capacity=capacity)
    canvases = [FakeCanvas(), FakeCanvas()]
    swaps: list[FakeCanvas] = []

    def swap(canvas):
        swaps.append(canvas)
        return canvases[len(swaps) % 2]

    messages: list[str] = []
    runner = ca_main.Runner(
        engine, canvases[0], swap, log=messages.append, palette=args.palette, age_mode=args.age_mode
    )
    runner.swaps = swaps  # type: ignore[attr-defined]
    return runner, messages


M3_KEYS = ("generation", "paused", "reason", "steps_back")


def m3_state(state: dict) -> dict:
    """The M3 fields of a snapshot's state; M4 adds ``edited`` and ``rule``."""
    return {key: state[key] for key in M3_KEYS}


def action(name: str, args: dict | None = None) -> dict:
    """The payload the supervisor sends for ``POST /api/v1/runtime/actions``."""
    return {
        "command": {
            "operation": "action",
            "run_id": "7",
            "expected_revision": None,
            "action": name,
            "target": None,
            "args": args or {},
        }
    }


class LiveControlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner, self.messages = make_runner("--seed", "4")
        self.live = LiveControl(self.runner, run_id="7")

    def act(self, name: str) -> dict:
        return m3_state(self.live.apply("command", action(name))["state"])

    def refused(self, name: str) -> RuntimeControlError:
        with self.assertRaises(RuntimeControlError) as caught:
            self.live.apply("command", action(name))
        return caught.exception

    def test_snapshot_reports_generation_state_and_history(self) -> None:
        for _ in range(3):
            self.runner.tick()
        snapshot = self.live.apply("snapshot", {})
        self.assertEqual(snapshot["run_id"], "7")
        self.assertEqual(snapshot["visualization_id"], "cellular_automata")
        self.assertEqual(
            snapshot["state"],
            {
                "generation": 3, "paused": False, "reason": None, "steps_back": 3,
                "edited": False, "rule": "B3/S23", "palette": "white", "age_mode": False,
                "automaton": "life", "states": 2, "seed": None, "restarts": 0,
            },
        )

    def test_pause_stops_generations_and_play_resumes(self) -> None:
        self.runner.tick()
        self.assertEqual(self.act("pause"), {"generation": 1, "paused": True, "reason": "user", "steps_back": 1})
        self.assertFalse(self.runner.tick())
        self.assertEqual(self.runner.generation, 1)
        self.assertEqual(self.act("play")["paused"], False)
        self.assertTrue(self.runner.tick())
        self.assertEqual(self.runner.generation, 2)

    def test_each_step_moves_exactly_one_generation(self) -> None:
        for _ in range(10):
            self.runner.tick()
        self.act("pause")
        boards = []
        for expected in range(9, -1, -1):
            state = self.act("step_back")
            self.assertEqual((state["generation"], state["steps_back"]), (expected, expected))
            boards.append(self.runner.engine.board.copy())
        # The panel shows the stepped board.
        drawn = self.runner.swaps[-1].lit
        self.assertEqual(drawn, {(int(x), int(y)) for y, x in np.argwhere(self.runner.engine.board)})
        self.assertEqual(self.refused("step_back").code, "invalid_value")
        for expected in range(1, 11):
            self.assertEqual(self.act("step_forward")["generation"], expected)
        # Stepping forward past the newest computes a new generation.
        self.assertEqual(self.act("step_forward"), {"generation": 11, "paused": True, "reason": "user", "steps_back": 11})

    def test_step_back_stops_at_the_oldest_kept_generation(self) -> None:
        # D-006: a full ring of 1,000 keeps 999 steps back.
        for _ in range(1200):
            self.runner.tick()
        self.act("pause")
        self.assertEqual(self.runner.steps_back, 999)
        for _ in range(999):
            self.act("step_back")
        self.assertEqual((self.runner.generation, self.runner.steps_back), (201, 0))
        error = self.refused("step_back")
        self.assertEqual((error.code, error.path), ("invalid_value", "step_back"))
        self.assertEqual(self.runner.generation, 201)

    def test_steps_are_refused_while_playing(self) -> None:
        self.runner.tick()
        for name in ("step_forward", "step_back"):
            with self.subTest(action=name):
                error = self.refused(name)
                self.assertEqual((error.code, error.path), ("invalid_value", name))
        self.assertEqual(self.runner.generation, 1)

    def test_unsupported_operations_and_actions(self) -> None:
        with self.assertRaises(RuntimeControlError) as caught:
            self.live.apply("stats", {})
        self.assertEqual(caught.exception.code, "invalid_operation")
        error = self.refused("rewind")
        self.assertEqual((error.code, error.path), ("invalid_path", "rewind"))
        for payload in ({}, {"command": "pause"}, None):
            with self.subTest(payload=payload):
                with self.assertRaises(RuntimeControlError) as caught:
                    self.live.apply("command", payload)
                self.assertEqual(caught.exception.code, "invalid_command")
        with self.assertRaises(RuntimeControlError) as caught:
            self.live.apply("command", {"command": {"operation": "structure.set"}})
        self.assertEqual(caught.exception.code, "invalid_operation")

    def test_revision_counts_applied_actions_only(self) -> None:
        self.act("pause")
        self.act("play")
        self.refused("step_back")
        self.assertEqual(self.live.apply("snapshot", {})["revision"], 2)


class AutoPauseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner, self.messages = make_runner("--start", "library", "--pattern", "classic/diehard")
        self.live = LiveControl(self.runner, run_id="7")

    def run_to_still(self) -> None:
        while self.runner.tick():
            pass

    def state(self) -> dict:
        return m3_state(self.live.apply("snapshot", {})["state"])

    def test_a_still_board_pauses_with_reason_still(self) -> None:
        self.run_to_still()
        self.assertEqual(self.state(), {"generation": 131, "paused": True, "reason": "still", "steps_back": 131})

    def test_play_and_step_on_a_still_board_advance_one_and_pause_again(self) -> None:
        # D-019.
        self.run_to_still()
        self.live.apply("command", action("step_forward"))
        self.assertEqual(self.state()["generation"], 132)
        self.assertEqual(self.state()["reason"], "still")
        self.live.apply("command", action("play"))
        self.assertTrue(self.runner.tick())
        self.assertFalse(self.runner.tick())
        self.assertEqual(self.state(), {"generation": 133, "paused": True, "reason": "still", "steps_back": 133})

    def test_replaying_history_into_a_still_board_pauses(self) -> None:
        self.run_to_still()
        for _ in range(5):
            self.live.apply("command", action("step_back"))
        self.assertEqual(self.state()["reason"], "user")
        self.live.apply("command", action("play"))
        ticks = 0
        while self.runner.tick():
            ticks += 1
        self.assertEqual(ticks, 5)
        self.assertEqual(self.state(), {"generation": 131, "paused": True, "reason": "still", "steps_back": 131})


class ServedPacingTests(unittest.TestCase):
    """run_paced with ``serve`` (A3, A8): sliced waits and no burst after a hold."""

    class _Runner:
        def __init__(self, clock) -> None:
            self.clock = clock
            self.held = False
            self.ticks = 0
            self.tick_times: list[float] = []

        def tick(self) -> bool:
            if self.held:
                return False
            self.ticks += 1
            self.tick_times.append(self.clock.now)
            return True

    def test_serves_at_least_every_slice_at_speed_one(self) -> None:
        clock = type("Clock", (), {"now": 0.0, "__call__": lambda self: self.now})()
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock.now += seconds

        serves: list[float] = []
        runner = self._Runner(clock)
        ca_main.run_paced(runner, 1, clock=clock, sleep=sleep, max_ticks=2, serve=lambda: serves.append(clock.now))
        self.assertEqual(runner.ticks, 2)
        self.assertLessEqual(max(sleeps), ca_main.SERVE_SLICE_SECONDS + 1e-9)
        gaps = [b - a for a, b in zip(serves, serves[1:])]
        self.assertLessEqual(max(gaps), ca_main.SERVE_SLICE_SECONDS + 1e-9)

    def test_play_after_a_hold_does_not_burst(self) -> None:
        clock = type("Clock", (), {"now": 0.0, "__call__": lambda self: self.now})()

        def sleep(seconds: float) -> None:
            clock.now += seconds

        runner = self._Runner(clock)
        calls = {"n": 0}

        def serve() -> None:
            calls["n"] += 1
            if runner.ticks == 2 and not runner.held and clock.now < 1.0:
                runner.held = True  # pause at about 0.2 s
            if runner.held and clock.now >= 1.0:
                runner.held = False  # play at 1.0 s

        ca_main.run_paced(runner, 10, clock=clock, sleep=sleep, max_ticks=200, serve=serve)
        after_play = [t for t in runner.tick_times if t >= 1.0]
        gaps = [b - a for a, b in zip(after_play, after_play[1:])]
        self.assertTrue(gaps)
        self.assertTrue(all(gap >= 0.1 - 1e-6 for gap in gaps), gaps)

    def test_a_direct_run_without_serve_still_holds(self) -> None:
        # A8: no runtime environment means no bridge and the M1 hold.
        runner, messages = make_runner("--start", "library", "--pattern", "classic/diehard")
        clock = type("Clock", (), {"now": 0.0, "__call__": lambda self: self.now})()
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock.now += seconds

        ca_main.run_paced(runner, 30, clock=clock, sleep=sleep, max_ticks=140)
        self.assertTrue(runner.held)
        self.assertEqual(sleeps[-1], ca_main.HOLD_POLL_SECONDS)
        self.assertEqual(messages, ["Still board at generation 131 (empty); holding it."])


class _StopLoop(Exception):
    pass


@unittest.skipUnless(_unix_sockets_are_available(), "Unix-domain sockets unavailable")
class EndToEndTests(unittest.TestCase):
    """The real server, client, listener, and bridge driving the run loop (A3)."""

    def start(self, speed: int) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.server = RuntimeControlServer("7", runtime_dir=directory.name)
        self.addCleanup(self.server.close)
        client = RuntimeControlClient(self.server.endpoint)
        self.runner, _ = make_runner("--seed", "4")
        live = LiveControl(self.runner, run_id="7")
        bridge = FrameBoundaryRuntimeBridge(max_pending=8, response_timeout=ca_main.BRIDGE_RESPONSE_SECONDS)
        stop = threading.Event()

        def serve() -> None:
            if stop.is_set():
                raise _StopLoop
            bridge.process_pending(live.apply, max_items=4)

        def loop() -> None:
            try:
                ca_main.run_paced(self.runner, speed, serve=serve)
            except _StopLoop:
                pass

        listener = start_listener(client.serve, bridge.handle, stop)
        render = threading.Thread(target=loop, daemon=True)
        render.start()

        def finish() -> None:
            stop.set()
            bridge.close()
            render.join(timeout=2.0)
            listener.join(timeout=2.0)

        self.addCleanup(finish)

    def send(self, name: str) -> tuple[dict, float]:
        started = time.monotonic()
        result = self.server.request("command", action(name), timeout=1.0)
        return result["state"], time.monotonic() - started

    def check_speed(self, speed: int) -> None:
        self.start(speed)
        time.sleep(1.2)
        state, elapsed = self.send("pause")
        self.assertLess(elapsed, 1.0)
        self.assertTrue(state["paused"])
        paused_at = state["generation"]
        self.assertGreaterEqual(paused_at, 1)
        time.sleep(0.3)
        snapshot = self.server.request("snapshot", {}, timeout=1.0)
        self.assertEqual(snapshot["state"]["generation"], paused_at)
        self.assertEqual(self.send("step_back")[0]["generation"], paused_at - 1)
        self.assertEqual(self.send("step_forward")[0]["generation"], paused_at)
        self.assertEqual(self.send("step_forward")[0]["generation"], paused_at + 1)
        state, elapsed = self.send("play")
        self.assertLess(elapsed, 1.0)
        self.assertFalse(state["paused"])
        time.sleep(1.2)
        later = self.server.request("snapshot", {}, timeout=1.0)["state"]["generation"]
        self.assertGreater(later, paused_at + 1)
        with self.assertRaises(RuntimeRemoteError) as caught:
            self.send("step_forward")
        self.assertEqual(caught.exception.code, "invalid_value")
        with self.assertRaises(RuntimeRemoteError) as caught:
            self.server.request("stats", {}, timeout=1.0)
        self.assertEqual(caught.exception.code, "invalid_operation")

    def test_speed_one(self) -> None:
        self.check_speed(1)

    def test_speed_thirty(self) -> None:
        self.check_speed(30)


if __name__ == "__main__":
    unittest.main()
