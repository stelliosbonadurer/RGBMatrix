"""Cellular automata M4: frame editing, the frame codec, RLE states, saved patterns.

A3, A4, and A6 of the editor-and-palettes plan (D-022 to D-024). The page side is
tests/js/cellular_automata_editor.test.mjs.
"""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest

import numpy as np

from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import (
    PROGRAM_CONFIG_ENVIRONMENT,
    FrameBoundaryRuntimeBridge,
    RuntimeControlClient,
    RuntimeControlError,
    RuntimeControlServer,
)
from matrix_controller.schema import ValidationError
from matrix_controller.web_service import _bounded_runtime_value
from my_programs.cellular_automata import main as ca_main
from my_programs.cellular_automata.config_file import (
    DEFAULT_PATH,
    MAX_PATTERNS,
    find_pattern,
    load_document,
    validate_document,
)
from my_programs.cellular_automata.engine import LifeEngine
from my_programs.cellular_automata.frame_codec import decode_frame, encode_frame
from my_programs.cellular_automata.history import HistoryRing
from my_programs.cellular_automata.live import LiveControl, start_listener
from my_programs.cellular_automata.rle import parse_rle
from my_programs.cellular_automata.rle_text import scan_rle
from my_programs.cellular_automata.rules import parse_rule
from tests.test_cellular_automata_live import action, make_runner
from tests.test_cellular_automata_main import parse
from tests.test_runtime_transport import _unix_sockets_are_available

GLIDER = "x = 3, y = 3, rule = B3/S23\nbo$2bo$3o!"


def pattern(name: str = "spinner", rle: str = "x = 3, y = 1\n3o!", automaton: str = "life") -> dict:
    return {"name": name, "automaton": automaton, "rle": rle}


class HistoryMetadataTests(unittest.TestCase):
    """D-023: each entry keeps its generation and an edited flag."""

    def test_pushes_label_the_next_generation_and_edits_keep_theirs(self) -> None:
        ring = HistoryRing(2, 2, capacity=5)
        ring.reset(np.zeros((2, 2), dtype=np.uint8))
        ring.push_slot()
        ring.push_slot()
        self.assertEqual((ring.current_generation, ring.current_edited), (2, False))
        ring.push_slot(2, edited=True)
        self.assertEqual((ring.current_generation, ring.current_edited), (2, True))
        ring.back()
        self.assertEqual((ring.current_generation, ring.current_edited), (2, False))

    def test_labels_survive_wrapping(self) -> None:
        ring = HistoryRing(1, 1, capacity=3)
        ring.reset(np.zeros((1, 1), dtype=np.uint8))
        for _ in range(7):
            ring.push_slot()
        self.assertEqual(ring.current_generation, 7)
        ring.back()
        ring.back()
        self.assertEqual(ring.current_generation, 5)
        self.assertFalse(ring.can_back)


class EngineEditTests(unittest.TestCase):
    """D-006, D-023: an edit is the new present; step back undoes it."""

    def setUp(self) -> None:
        board = np.zeros((16, 16), dtype=np.uint8)
        board[5, 4:7] = 1  # a blinker
        self.engine = LifeEngine(parse_rule("life"), board)
        for _ in range(4):
            self.engine.step()

    def edited_board(self) -> np.ndarray:
        board = self.engine.board.copy()
        board[12, 12] = 1
        return board

    def test_an_edit_keeps_the_generation_and_drops_the_future(self) -> None:
        self.engine.step_back()
        self.engine.step_back()
        original = self.engine.board.copy()
        self.assertEqual(self.engine.generation, 2)
        self.assertTrue(self.engine.edit(self.edited_board()))
        self.assertEqual((self.engine.generation, self.engine.edited), (2, True))
        self.assertFalse(self.engine.history.can_forward)
        self.assertEqual(self.engine.board[12, 12], 1)
        # Step back shows the original generation 2; forward replays the edit.
        self.assertTrue(self.engine.step_back())
        self.assertEqual((self.engine.generation, self.engine.edited), (2, False))
        np.testing.assert_array_equal(self.engine.board, original)
        self.engine.step()
        self.assertEqual((self.engine.generation, self.engine.edited), (2, True))
        self.assertEqual(self.engine.board[12, 12], 1)

    def test_play_continues_from_the_edit(self) -> None:
        edited = self.edited_board()
        self.engine.edit(edited)
        self.engine.step()
        self.assertEqual((self.engine.generation, self.engine.edited), (5, False))
        # A lone cell dies; the blinker keeps blinking.
        self.assertEqual(self.engine.board[12, 12], 0)
        self.assertEqual(int(np.count_nonzero(self.engine.board)), 3)

    def test_an_unchanged_board_adds_nothing(self) -> None:
        before = len(self.engine.history)
        self.assertFalse(self.engine.edit(self.engine.board.copy()))
        self.assertEqual(len(self.engine.history), before)
        self.assertFalse(self.engine.edited)


class FrameCodecTests(unittest.TestCase):
    """D-022: 32 strings of 128 hex digits, within the relay's limits."""

    def test_round_trip_fits_the_relay(self) -> None:
        board = np.random.default_rng(3).integers(0, 16, size=(64, 64), dtype=np.uint8)
        frame = encode_frame(board)
        self.assertEqual((frame["width"], frame["height"], len(frame["rows"])), (64, 64, 32))
        self.assertTrue(all(len(row) == 128 for row in frame["rows"]))
        # The relay passes it unchanged (no string over 256, no list over 32).
        self.assertEqual(_bounded_runtime_value({"rows": frame["rows"]}, label="args"), {"rows": frame["rows"]})
        np.testing.assert_array_equal(decode_frame(frame, 64, 64, 16), board)

    def test_smaller_boards_use_fewer_strings(self) -> None:
        board = np.zeros((32, 32), dtype=np.uint8)
        board[1, 2] = 1
        frame = encode_frame(board)
        self.assertEqual(len(frame["rows"]), 8)
        np.testing.assert_array_equal(decode_frame(frame, 32, 32, 2), board)

    def test_bad_payloads_are_refused(self) -> None:
        good = encode_frame(np.zeros((64, 64), dtype=np.uint8))["rows"]
        cases = {
            "not a list": {"rows": "0" * 128},
            "missing": {},
            "too few": {"rows": good[:-1]},
            "short string": {"rows": good[:-1] + ["0" * 127]},
            "not hex": {"rows": good[:-1] + ["g" * 128]},
            "upper case": {"rows": good[:-1] + ["A" * 128]},
            "state too high": {"rows": good[:-1] + ["2" * 128]},
            "not strings": {"rows": [0] * 32},
        }
        for label, payload in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                decode_frame(payload, 64, 64, 2)

    def test_too_large_a_board_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            encode_frame(np.zeros((64, 128), dtype=np.uint8))


class LiveFrameTests(unittest.TestCase):
    """A6: get_frame and set_frame through LiveControl."""

    def setUp(self) -> None:
        self.runner, _ = make_runner("--start", "library", "--pattern", "classic/glider")
        self.live = LiveControl(self.runner, run_id="7")
        for _ in range(5):
            self.runner.tick()

    def command(self, name: str, args: dict | None = None) -> dict:
        return self.live.apply("command", action(name, args))

    def refused(self, name: str, args: dict | None = None) -> RuntimeControlError:
        with self.assertRaises(RuntimeControlError) as caught:
            self.command(name, args)
        return caught.exception

    def test_frames_are_refused_while_playing(self) -> None:
        for name in ("get_frame", "set_frame"):
            with self.subTest(name):
                error = self.refused(name, {"rows": []})
                self.assertEqual(error.code, "invalid_value")
                self.assertIn("pause before editing", str(error))

    def test_get_frame_returns_the_board_without_a_revision(self) -> None:
        self.command("pause")
        revision = self.live.revision
        reply = self.command("get_frame")
        self.assertEqual(self.live.revision, revision)
        board = decode_frame(reply["frame"], 64, 64, 2)
        np.testing.assert_array_equal(board, self.runner.board)
        self.assertEqual(reply["state"]["rule"], "B3/S23")

    def test_set_frame_edits_draws_and_step_back_undoes(self) -> None:
        self.command("pause")
        original = self.runner.board.copy()
        edited = original.copy()
        edited[0, 0] = 1
        swaps = len(self.runner.swaps)
        reply = self.command("set_frame", encode_frame(edited))
        state = reply["state"]
        self.assertEqual((state["generation"], state["edited"], state["paused"]), (5, True, True))
        np.testing.assert_array_equal(decode_frame(reply["frame"], 64, 64, 2), edited)
        self.assertEqual(len(self.runner.swaps), swaps + 1)  # drawn at once
        back = self.command("step_back", {"frame": True})
        self.assertEqual((back["state"]["generation"], back["state"]["edited"]), (5, False))
        np.testing.assert_array_equal(decode_frame(back["frame"], 64, 64, 2), original)
        forward = self.command("step_forward", {"frame": True})
        self.assertTrue(forward["state"]["edited"])
        np.testing.assert_array_equal(decode_frame(forward["frame"], 64, 64, 2), edited)

    def test_play_continues_from_the_edit(self) -> None:
        self.command("pause")
        edited = np.zeros((64, 64), dtype=np.uint8)
        edited[10, 10:13] = 1  # a blinker
        self.command("set_frame", encode_frame(edited))
        self.command("play")
        self.runner.tick()
        self.assertEqual(self.runner.generation, 6)
        self.assertEqual(sorted(zip(*np.nonzero(self.runner.board))), [(9, 11), (10, 11), (11, 11)])
        # The frame is only sent with a paused reply.
        self.assertNotIn("frame", self.command("pause"))

    def test_a_stale_edit_is_refused(self) -> None:
        # Review finding 4: another device stepped after this page loaded the frame.
        reply = self.command("pause", {"frame": True})
        loaded = reply["revision"]
        self.command("step_forward")
        edited = self.runner.board.copy()
        edited[0, 0] = 1
        payload = action("set_frame", encode_frame(edited))
        payload["command"]["expected_revision"] = loaded
        with self.assertRaises(RuntimeControlError) as caught:
            self.live.apply("command", payload)
        self.assertEqual(caught.exception.code, "revision_conflict")
        self.assertFalse(self.runner.edited)
        payload["command"]["expected_revision"] = self.live.revision
        self.assertTrue(self.live.apply("command", payload)["state"]["edited"])

    def test_bad_frames_are_invalid_values(self) -> None:
        self.command("pause")
        rows = encode_frame(self.runner.board)["rows"]
        for args in ({"rows": rows[:5]}, {"rows": rows[:-1] + ["2" * 128]}, {}):
            with self.subTest(args=str(args)[:30]):
                self.assertEqual(self.refused("set_frame", args).code, "invalid_value")
        self.assertFalse(self.runner.edited)


class LargeBoardTests(unittest.TestCase):
    """Review finding 5: a board too large to edit never fails another action."""

    def test_actions_still_work_and_get_frame_says_why(self) -> None:
        board = np.zeros((64, 128), dtype=np.uint8)
        board[10, 10:13] = 1
        engine = LifeEngine(parse_rule("life"), board)
        runner = ca_main.Runner(engine, _Canvas(), lambda canvas: canvas, log=lambda _text: None)
        live = LiveControl(runner, run_id="7")
        reply = live.apply("command", action("pause", {"frame": True}))
        self.assertTrue(reply["state"]["paused"])
        self.assertNotIn("frame", reply)
        with self.assertRaises(RuntimeControlError) as caught:
            live.apply("command", action("get_frame"))
        self.assertEqual(caught.exception.code, "invalid_value")
        self.assertIn("too large to edit", str(caught.exception))


class _Canvas:
    def Clear(self) -> None:
        pass

    def SetPixel(self, *_args) -> None:
        pass


class RleStateTests(unittest.TestCase):
    """A2: multi-state letters scan; Life refuses states above 1."""

    def test_multi_state_letters(self) -> None:
        scanned = scan_rle("x = 4, y = 2\n.AB$2C!")
        self.assertEqual(scanned.runs, ((0, 1, 1, 1), (0, 2, 1, 2), (1, 0, 2, 3)))
        self.assertEqual(scanned.max_state, 3)
        with self.assertRaisesRegex(ValueError, "state 3"):
            parse_rle("x = 4, y = 2\n.AB$2C!")
        cells = parse_rle("x = 4, y = 2\n.AB$2C!", max_state=3).cells
        self.assertEqual(cells.tolist(), [[0, 1, 2, 0], [3, 3, 0, 0]])

    def test_two_state_files_still_parse(self) -> None:
        self.assertEqual(parse_rle(GLIDER).cells.tolist(), [[0, 1, 0], [0, 0, 1], [1, 1, 1]])


class ConfigFileTests(unittest.TestCase):
    """A3: the saved-pattern file and its NumPy-free check (D-024)."""

    def test_the_tracked_default_is_valid_and_empty(self) -> None:
        self.assertEqual(load_document(None), {"patterns": []})
        self.assertEqual(json.loads(DEFAULT_PATH.read_text()), {"patterns": []})

    def test_a_good_document_passes(self) -> None:
        validate_document({"patterns": [
            pattern(), pattern("glider", GLIDER), pattern("Ünïcode ok"),
            pattern("preset rule", "x = 3, y = 1, rule = highlife\n3o!"),
        ]})

    def test_bad_documents_are_refused(self) -> None:
        big = "x = 65, y = 1\n65o!"
        cases = {
            "not an object": [],
            "extra key": {"patterns": [], "other": 1},
            "patterns not a list": {"patterns": {}},
            "too many": {"patterns": [pattern(f"p{n}") for n in range(MAX_PATTERNS + 1)]},
            "missing field": {"patterns": [{"name": "a", "rle": GLIDER}]},
            "empty name": {"patterns": [pattern("")]},
            "long name": {"patterns": [pattern("x" * 41)]},
            "outer space": {"patterns": [pattern(" a")]},
            "control char": {"patterns": [pattern("a\nb")]},
            "leading dash": {"patterns": [pattern("-glider")]},
            "invisible char": {"patterns": [pattern("a\u200db")]},
            "unparsable rule": {"patterns": [pattern(rle="x = 3, y = 1, rule = B3/S23:T64,64\n3o!")]},
            "named rule": {"patterns": [pattern(rle="x = 3, y = 1, rule = LifeHistory\n3o!")]},
            "unknown automaton": {"patterns": [pattern(automaton="lenia")]},
            "bad rle": {"patterns": [pattern(rle="x = 3, y = 1\n3z!")]},
            "too large": {"patterns": [pattern(rle=big)]},
            "too many states": {"patterns": [pattern(rle="x = 1, y = 1\nB!")]},
            "rle not text": {"patterns": [pattern(rle=5)]},
            "duplicate": {"patterns": [pattern(), pattern()]},
        }
        for label, document in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                validate_document(document)

    def test_the_registry_uses_it(self) -> None:
        spec = build_default_registry().get("cellular_automata").program_file("config")
        spec.validate({"patterns": [pattern()]})
        with self.assertRaises(ValidationError):
            spec.validate({"patterns": [pattern(), pattern()]})

    def test_find_pattern(self) -> None:
        document = {"patterns": [pattern("glider", GLIDER)]}
        self.assertEqual(find_pattern(document, "life", "glider")["rle"], GLIDER)
        with self.assertRaisesRegex(ValueError, "no saved life pattern named 'gone'"):
            find_pattern(document, "life", "gone")


class SavedStartTests(unittest.TestCase):
    """A4: launching a saved pattern by name (D-024, D-010)."""

    environ = {PROGRAM_CONFIG_ENVIRONMENT: json.dumps({"patterns": [pattern("glider", GLIDER)]})}

    def test_a_saved_pattern_starts_centered_with_its_rule(self) -> None:
        args = parse("--start", "saved", "--saved-pattern", "glider")
        plan = ca_main.resolve_start(args, 64, 64, self.environ)
        self.assertEqual(plan.source, "saved pattern 'glider'")
        self.assertEqual(plan.rule.notation, "B3/S23")
        self.assertEqual(sorted(zip(*np.nonzero(plan.board))), [(30, 31), (31, 32), (32, 30), (32, 31), (32, 32)])

    def test_a_chosen_rule_overrides(self) -> None:
        args = parse("--start", "saved", "--saved-pattern", "glider", "--rule", "highlife")
        plan = ca_main.resolve_start(args, 64, 64, self.environ)
        self.assertEqual(plan.rule.notation, "B36/S23")
        self.assertIn("overrides", plan.notes[0])

    def test_a_missing_name_fails_clearly(self) -> None:
        args = parse("--start", "saved", "--saved-pattern", "gone")
        with self.assertRaisesRegex(ValueError, "no saved life pattern named 'gone'"):
            ca_main.resolve_start(args, 64, 64, self.environ)
        # Without an override the tracked default (empty) is read.
        with self.assertRaisesRegex(ValueError, "no saved life pattern"):
            ca_main.resolve_start(args, 64, 64, {})

    def test_the_registry_needs_a_name_for_a_saved_start(self) -> None:
        spec = build_default_registry().get("cellular_automata")
        with self.assertRaisesRegex(ValidationError, "choose a saved pattern"):
            spec.validate_parameters({"start": "saved"})
        with self.assertRaisesRegex(ValidationError, "saved_pattern"):
            spec.validate_parameters({"start": "saved", "saved_pattern": " padded"})
        # A hidden name is still passed, so it is checked on every start (D-014).
        with self.assertRaisesRegex(ValidationError, "starts with '-'"):
            spec.validate_parameters({"start": "random", "saved_pattern": "-glider"})
        values = spec.validate_parameters({"start": "saved", "saved_pattern": "glider"})
        self.assertEqual(values["saved_pattern"], "glider")
        argv = spec.build_argv("python3", values)
        self.assertEqual(argv[argv.index("--saved-pattern") + 1], "glider")
        self.assertEqual(argv[argv.index("--start") + 1], "saved")


class _StopLoop(Exception):
    pass


@unittest.skipUnless(_unix_sockets_are_available(), "Unix-domain sockets unavailable")
class FrameEndToEndTests(unittest.TestCase):
    """A6 over the real server, client, listener, and bridge at top speed."""

    def test_pause_edit_and_play_over_the_transport(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        server = RuntimeControlServer("7", runtime_dir=directory.name)
        self.addCleanup(server.close)
        runner, _ = make_runner("--seed", "4")
        live = LiveControl(runner, run_id="7")
        bridge = FrameBoundaryRuntimeBridge(max_pending=8, response_timeout=ca_main.BRIDGE_RESPONSE_SECONDS)
        stop = threading.Event()

        def serve() -> None:
            if stop.is_set():
                raise _StopLoop
            bridge.process_pending(live.apply, max_items=4)

        def loop() -> None:
            try:
                ca_main.run_paced(runner, 30, serve=serve)
            except _StopLoop:
                pass

        listener = start_listener(RuntimeControlClient(server.endpoint).serve, bridge.handle, stop)
        render = threading.Thread(target=loop, daemon=True)
        render.start()

        def finish() -> None:
            stop.set()
            bridge.close()
            render.join(timeout=2.0)
            listener.join(timeout=2.0)

        self.addCleanup(finish)
        time.sleep(0.5)
        paused = server.request("command", action("pause", {"frame": True}), timeout=1.0)
        generation = paused["state"]["generation"]
        board = decode_frame(paused["frame"], 64, 64, 2)
        board[:] = 0
        board[20, 20:23] = 1
        rows = _bounded_runtime_value({"rows": encode_frame(board)["rows"]}, label="args")
        edited = server.request("command", action("set_frame", rows), timeout=1.0)
        self.assertEqual((edited["state"]["generation"], edited["state"]["edited"]), (generation, True))
        server.request("command", action("play"), timeout=1.0)
        time.sleep(0.4)
        later = server.request("command", action("pause", {"frame": True}), timeout=1.0)
        self.assertGreater(later["state"]["generation"], generation)
        # Only the blinker from the edit remains.
        self.assertEqual(int(np.count_nonzero(decode_frame(later["frame"], 64, 64, 2))), 3)


if __name__ == "__main__":
    unittest.main()
