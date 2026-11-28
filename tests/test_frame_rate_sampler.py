"""The supervisor's frame-rate sampler and rolling window (fft-live-fps M2)."""

from __future__ import annotations

import importlib.util
import json
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from matrix_controller.frame_rate import (
    FrameRateHistory,
    FrameRateHistoryError,
    FrameRateLog,
    FrameRateSampler,
    FrameRateWindow,
    MAX_FRAME_RATE_HISTORY_RECORDS,
    read_pi_environment,
)
from matrix_controller.runtime_transport import (
    RuntimeNotReady,
    RuntimeRemoteError,
    RuntimeRunMismatch,
    RuntimeTimeout,
)

# The child's counter, loaded by path so the FFT package's ``core`` never lands on
# sys.path for the control-plane suites. It imports only the standard library.
_COUNTER_PATH = (
    Path(__file__).resolve().parent.parent
    / "my_programs" / "fft_program" / "core" / "frame_rate.py"
)
_spec = importlib.util.spec_from_file_location("_fft_frame_rate_for_sampler", _COUNTER_PATH)
assert _spec is not None and _spec.loader is not None
_counter_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_counter_module)
FrameRateCounter = _counter_module.FrameRateCounter

NS = 1_000_000_000
MS = 1_000_000


def reply(
    at_s: float,
    swap: int,
    unique: int | None = None,
    published: int | None = None,
    *,
    window: int | None = None,
    slowest_ms: float | None = None,
    revision: int = 1,
    run_id: str = "7",
) -> dict[str, Any]:
    return {
        "protocol_version": 1,
        "run_id": run_id,
        "visualization_id": "fft",
        "revision": revision,
        "monotonic_ns": int(at_s * NS),
        "swap_frames": swap,
        "unique_content_frames": swap if unique is None else unique,
        "published_content_frames": swap if published is None else published,
        "last_swap_ns": int(at_s * NS),
        "slowest_frame_window": window,
        "slowest_frame_interval_ns": None if slowest_ms is None else int(slowest_ms * MS),
    }


def snapshot(
    *,
    revision: int = 1,
    run_id: str = "7",
    backend: str = "direct",
) -> dict[str, Any]:
    projection = {
        "min_freq": 80.0,
        "max_freq": 8_000.0,
        "noise_floor_dbfs": -72.0,
        "aggregation": "max",
        "weight_points": [[0.0, 1.0], [1.0, 1.0]],
        "frequency_scale": "log",
        "floor_points": [{"position": 0.0, "offset_db": 0.0}],
    }
    # Differs only in scale, which still splits a projection
    # (fft-frequency-projection D-019); "four" differs only in its floor curve
    # (D-015), so the distinct count is 3.
    alternate = {**projection, "frequency_scale": "linear"}
    shaped = {**projection, "floor_points": [{"position": 0.5, "offset_db": 6.0}]}
    return {
        "protocol_version": 1,
        "run_id": run_id,
        "visualization_id": "fft",
        "revision": revision,
        "connected": True,
        "structure": {
            "output_backend": backend,
            "analyzers": [{"analyzer_id": "main-audio"}],
            "layers": [
                {
                    "layer_id": "one",
                    "layer_type": "current-bars",
                    "analyzer_id": "main-audio",
                    "visible": True,
                    "settings": projection,
                },
                {
                    "layer_id": "two",
                    "layer_type": "current-bars",
                    "analyzer_id": "main-audio",
                    "visible": False,
                    "settings": projection,
                },
                {
                    "layer_id": "three",
                    "layer_type": "current-bars",
                    "analyzer_id": "main-audio",
                    "visible": True,
                    "settings": alternate,
                },
                {
                    "layer_id": "four",
                    "layer_type": "current-bars",
                    "analyzer_id": "main-audio",
                    "visible": False,
                    "settings": shaped,
                },
            ],
            "capabilities": {"large": "not part of structure.set"},
        },
    }


class WindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = FrameRateWindow(window_seconds=10, settle_seconds=4)
        self.requests = 0

    def add(self, item: dict[str, Any], *, received_at: float | None = None) -> None:
        self.window.add(
            item,
            run_id=7,
            requests_before=self.requests,
            received_at=item["monotonic_ns"] / NS if received_at is None else received_at,
        )
        self.requests += 1

    def test_nothing_before_the_first_reply(self) -> None:
        self.assertIsNone(self.window.public(0.0))

    def test_settle_reports_measuring_with_null_rates(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(102, 120))
        result = self.window.public(102.5)
        self.assertEqual(result["state"], "measuring")
        self.assertEqual((result["run_id"], result["revision"]), (7, 1))
        self.assertEqual(result["age_seconds"], 0.5)
        for name in ("swap_fps", "latest_swap_fps", "fresh_share", "slowest_frame_ms"):
            self.assertIsNone(result[name], name)

    def test_rates_are_counter_differences_over_the_child_span(self) -> None:
        # Settle ends at 104: the pairs are 104-106 and 106-108.5 only.
        self.add(reply(100, 0, 0, 0))
        self.add(reply(102, 500, 10, 10))  # settle; a launch burst never counts
        self.add(reply(104, 1000, 600, 610))
        self.add(reply(106, 1120, 660, 672))
        self.add(reply(108.5, 1270, 735, 750))
        result = self.window.public(109.0)
        self.assertEqual(result["state"], "live")
        self.assertEqual(result["window_seconds"], 4.5)
        self.assertEqual(result["swap_fps"], round(270 / 4.5, 2))
        self.assertEqual(result["unique_content_fps"], round(135 / 4.5, 2))
        self.assertEqual(result["published_content_fps"], round(140 / 4.5, 2))
        self.assertEqual(result["fresh_share"], 0.5)
        self.assertEqual(result["latest_swap_fps"], 60.0)
        self.assertEqual(result["window_min_swap_fps"], 60.0)
        self.assertEqual(result["window_max_swap_fps"], 60.0)

    def test_window_keeps_about_ten_seconds(self) -> None:
        for index in range(20):
            self.add(reply(100 + 2 * index, 60 * 2 * index))
        result = self.window.public(138.0)
        self.assertEqual(result["window_seconds"], 10.0)
        self.assertEqual(result["swap_fps"], 60.0)

    def test_real_spacing_slightly_over_two_seconds_keeps_ten_seconds(self) -> None:
        # Review R1: the sampler waits 2 s and then does the round trip.
        for index in range(20):
            at = 100 + 2.005 * index
            self.add(reply(at, round(60 * (at - 100))))
        result = self.window.public(140.0)
        self.assertGreaterEqual(result["window_seconds"], 10.0)
        self.assertLess(result["window_seconds"], 12.1)

    def test_a_gap_longer_than_the_window_stays_live(self) -> None:
        # Review R3: the old end is kept, so recovery doesn't flash "Measuring…".
        self.add(reply(100, 0))
        self.add(reply(104, 240))
        self.add(reply(106, 360))
        self.add(reply(122, 1320))
        result = self.window.public(122.0)
        self.assertEqual(result["state"], "live")
        self.assertEqual(result["window_seconds"], 16.0)
        self.assertEqual(result["swap_fps"], 60.0)
        self.add(reply(124, 1440))
        self.add(reply(132, 1920))
        self.assertEqual(self.window.public(132.0)["window_seconds"], 10.0)

    def test_min_max_and_latest_come_from_sample_pairs(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 0))
        self.add(reply(106, 120))   # 60 fps
        self.add(reply(108, 180))   # 30 fps
        self.add(reply(110, 280))   # 50 fps
        result = self.window.public(110.0)
        self.assertEqual(result["latest_swap_fps"], 50.0)
        self.assertEqual(result["window_min_swap_fps"], 30.0)
        self.assertEqual(result["window_max_swap_fps"], 60.0)
        self.assertEqual(result["swap_fps"], round(280 / 6, 2))

    def test_a_stall_reads_as_zero_and_fresh_share_is_null(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 240, 120, 120))
        self.add(reply(106, 240, 120, 120))
        result = self.window.public(106.0)
        self.assertEqual(result["swap_fps"], 0.0)
        self.assertEqual(result["latest_swap_fps"], 0.0)
        self.assertIsNone(result["fresh_share"])

    def test_a_gap_between_samples_still_averages_correctly(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 240))
        self.add(reply(110, 600))   # samples at 106 and 108 were lost
        self.assertEqual(self.window.public(110.0)["swap_fps"], 60.0)

    def test_revision_change_starts_a_new_period_with_its_own_settle(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 240))
        self.add(reply(106, 360))
        self.assertEqual(self.window.public(106.0)["state"], "live")
        self.add(reply(108, 480, revision=2))
        self.add(reply(110, 600, revision=2))
        result = self.window.public(110.0)
        self.assertEqual(result["state"], "measuring")
        self.assertEqual(result["revision"], 2)
        self.add(reply(112, 720, revision=2))
        self.add(reply(114, 840, revision=2))
        result = self.window.public(114.0)
        self.assertEqual(result["state"], "live")
        self.assertEqual(result["window_seconds"], 2.0)

    def test_counters_moving_backward_restart_the_period(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 240))
        self.add(reply(106, 360))
        self.add(reply(108, 10))
        self.assertEqual(self.window.public(108.0)["state"], "measuring")

    def test_malformed_reply_is_rejected_and_changes_nothing(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(104, 240))
        self.add(reply(106, 360))
        before = self.window.public(106.0)
        for bad in (
            {**reply(108, 480), "swap_frames": "480"},
            {**reply(108, 480), "monotonic_ns": None},
            {**reply(108, 480), "slowest_frame_window": 1.5},
            {**reply(108, 480), "unique_content_frames": True},
            ["not", "an", "object"],
        ):
            with self.assertRaises(ValueError):
                self.window.add(bad, run_id=7, requests_before=9, received_at=108.0)
        self.assertEqual(self.window.public(106.0), before)

    def test_repeated_or_null_slowest_windows_are_ignored(self) -> None:
        # Settle ends at 104 (request index 2), so windows from id 3 count.
        self.add(reply(100, 0, window=None))
        self.add(reply(102, 120, window=0, slowest_ms=90))
        self.add(reply(104, 240, window=1, slowest_ms=80))
        self.add(reply(106, 360, window=2, slowest_ms=70))  # started before settle end
        self.assertIsNone(self.window.public(106.0)["slowest_frame_ms"])
        self.add(reply(108, 480, window=3, slowest_ms=20))
        self.add(reply(110, 480, window=3, slowest_ms=20))  # stall: repeat ignored
        self.add(reply(112, 600, window=4, slowest_ms=None))
        self.add(reply(114, 720, window=6, slowest_ms=25))
        result = self.window.public(114.0)
        self.assertEqual(result["slowest_frame_ms"], 25.0)
        self.assertEqual(result["latest_slowest_frame_ms"], 25.0)
        self.assertEqual(list(self.window._slowest), [(108 * NS, 20 * MS), (114 * NS, 25 * MS)])

    def test_slowest_reports_age_out_with_the_window(self) -> None:
        self.add(reply(100, 0))
        self.add(reply(102, 120, window=0))
        self.add(reply(104, 240, window=1))
        self.add(reply(106, 360, window=2))
        self.add(reply(108, 480, window=3, slowest_ms=40))
        self.assertEqual(self.window.public(108.0)["slowest_frame_ms"], 40.0)
        for index, at in enumerate((110, 112, 114, 116, 118, 120), start=4):
            self.add(reply(at, 480 + 120 * index, window=index, slowest_ms=17))
        result = self.window.public(120.0)
        self.assertEqual(result["slowest_frame_ms"], 17.0)


class _Child:
    """A fake FFT child: the real counter with injected frame timestamps."""

    def __init__(self, start_s: float = 100.0) -> None:
        self.now_ns = int(start_s * NS)
        self.counter = FrameRateCounter(clock=lambda: self.now_ns)
        self.sequence = 0
        self.revision = 1

    def frames(self, count: int, interval_ms: float) -> None:
        for _ in range(count):
            self.now_ns += int(interval_ms * MS)
            self.sequence += 1
            self.counter.record_swap(self.sequence)

    def idle(self, seconds: float) -> None:
        self.now_ns += int(seconds * NS)

    def stats(self) -> dict[str, Any]:
        result = {"run_id": "7", "revision": self.revision}
        result.update(self.counter.sample())
        result["published_content_frames"] = self.sequence
        return result


class RealCounterTests(unittest.TestCase):
    """Criterion 4: each window's slowest is used at most once through a stall."""

    def setUp(self) -> None:
        self.child = _Child()
        self.window = FrameRateWindow(window_seconds=10, settle_seconds=4)
        self.requests = 0
        # Every slowest report the window ever accepted, keyed by reply time
        # (reports age out of the window, so collect them as they arrive).
        self.accepted: dict[int, int] = {}

    def sample(self) -> dict[str, Any] | None:
        self.window.add(
            self.child.stats(),
            run_id=7,
            requests_before=self.requests,
            received_at=self.child.now_ns / NS,
        )
        self.requests += 1
        self.accepted.update(self.window._slowest)
        return self.window.public(self.child.now_ns / NS)

    def test_launch_hitch_dip_and_stall_are_each_reported_once(self) -> None:
        child = self.child
        child.frames(1, 400)          # launch hitch, inside settle
        child.frames(100, 16)
        self.sample()                 # t ~ 102.0
        for _ in range(3):
            child.frames(125, 16)
            self.sample()             # 104, 106, 108
        child.frames(60, 16)
        child.frames(1, 45)           # a dip well after settle
        child.frames(64, 16)
        self.sample()                 # 110: closes the dip's window
        child.frames(125, 16)
        result = self.sample()        # 112: reports it
        self.assertEqual(result["slowest_frame_ms"], 45.0)
        child.idle(5)                 # render stall: no swaps across two samples
        stalled = self.sample()
        child.idle(2)
        self.sample()
        self.assertEqual(stalled["latest_swap_fps"], 0.0)
        child.frames(125, 16)         # resume: the first interval is the stall
        self.sample()
        child.frames(125, 16)
        result = self.sample()
        self.assertGreater(result["slowest_frame_ms"], 7000)

        accepted = list(self.accepted.values())
        self.assertNotIn(400 * MS, accepted)           # settle hitch never counts
        self.assertEqual(accepted.count(45 * MS), 1)   # the dip once
        stall = [value for value in accepted if value > 1 * NS]
        self.assertEqual(len(stall), 1)                # the stall once


    def test_a_hitch_during_settle_never_counts_and_one_after_does(self) -> None:
        # The hitch lands between the first reply and settle end, which is the case
        # the ``requests_before + 1`` bound exists for.
        child = self.child
        child.frames(1, 16)
        self.sample()                 # first reply: settle ends 4 s later
        child.frames(125, 16)
        self.sample()                 # +2 s
        child.frames(60, 16)
        child.frames(1, 300)          # hitch inside settle
        child.frames(52, 16)
        self.sample()                 # +4.09 s: first reply past settle end; the
                                      # hitch's window began at the +2 s request
        child.frames(1, 16)
        self.sample()                 # +4.11 s: opens the next window
        child.frames(60, 16)
        child.frames(1, 70)           # hitch after settle
        child.frames(60, 16)
        for _ in range(4):
            self.sample()
            child.frames(125, 16)
        accepted = list(self.accepted.values())
        self.assertNotIn(300 * MS, accepted)
        self.assertEqual(accepted.count(70 * MS), 1)


class FakeSupervisor:
    def __init__(self) -> None:
        self.state = "running"
        self.run_id = 7
        self.available = True
        self.calls: list[dict[str, Any]] = []
        self.replies: list[Any] = []
        self.snapshot_calls: list[dict[str, Any]] = []
        self.snapshots: list[Any] = []
        self.snapshot_hook = None
        self.parameters = {"audio_source": "usb-mic"}
        self.matrix_settings = {"led_rows": 64, "led_cols": 64}

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "run_id": self.run_id,
            "parameters": dict(self.parameters),
            "matrix_settings": dict(self.matrix_settings),
            "runtime_control": {"available": self.available, "connected": False},
        }

    def runtime_stats(self, *, run_id=None, timeout=None):
        self.calls.append({"run_id": run_id, "timeout": timeout})
        item = self.replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def runtime_snapshot(self, *, run_id=None, timeout=None):
        self.snapshot_calls.append({"run_id": run_id, "timeout": timeout})
        if self.snapshot_hook is not None:
            self.snapshot_hook()
        item = self.snapshots.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class SamplerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.supervisor = FakeSupervisor()
        self.now = 100.0
        self.logged: list[str] = []
        self.sampler = FrameRateSampler(
            self.supervisor,
            clock=lambda: self.now,
            log=self.logged.append,
        )

    def test_nothing_is_sent_unless_a_live_control_child_runs(self) -> None:
        for state, available in (("idle", True), ("starting", True), ("running", False)):
            self.supervisor.state = state
            self.supervisor.available = available
            self.sampler.sample_once()
        self.assertEqual(self.supervisor.calls, [])
        self.assertIsNone(self.sampler.frame_rate(self.supervisor.status()))

    def test_sends_with_the_run_id_and_a_short_timeout(self) -> None:
        self.supervisor.replies.append(reply(100, 0))
        self.sampler.sample_once()
        self.assertEqual(self.supervisor.calls, [{"run_id": 7, "timeout": 0.5}])
        result = self.sampler.frame_rate(self.supervisor.status())
        self.assertEqual(result["state"], "measuring")
        self.assertEqual(result["run_id"], 7)

    def test_not_ready_is_skipped_and_not_counted(self) -> None:
        self.supervisor.replies.extend(
            [RuntimeNotReady("not yet"), RuntimeNotReady("not yet"), reply(100, 0)]
        )
        for _ in range(3):
            self.sampler.sample_once()
        self.assertEqual(self.sampler._requests, 1)
        self.assertEqual(self.logged, [])

    def test_transport_errors_are_counted_and_keep_the_window(self) -> None:
        self.supervisor.replies.extend(
            [reply(100, 0), reply(104, 240), RuntimeTimeout("slow"), reply(108, 480)]
        )
        for _ in range(4):
            self.sampler.sample_once()
        self.assertEqual(self.sampler._requests, 4)
        result = self.sampler.frame_rate(self.supervisor.status())
        self.assertEqual(result["swap_fps"], 60.0)
        self.assertEqual(self.logged, ["frame-rate stats failed: RuntimeTimeout"])

    def test_a_child_without_stats_is_not_asked_again_this_run(self) -> None:
        self.supervisor.replies.append(
            RuntimeRemoteError("invalid_operation", "runtime operation is unsupported")
        )
        self.sampler.sample_once()
        self.sampler.sample_once()
        self.assertEqual(len(self.supervisor.calls), 1)
        self.assertIsNone(self.sampler.frame_rate(self.supervisor.status()))
        self.supervisor.run_id = 8
        self.supervisor.replies.append(reply(100, 0, run_id="8"))
        self.sampler.sample_once()
        self.assertEqual(len(self.supervisor.calls), 2)
        self.assertEqual(self.sampler.frame_rate(self.supervisor.status())["run_id"], 8)

    def test_run_switch_and_stop_reset_the_window(self) -> None:
        self.supervisor.replies.extend([reply(100, 0), reply(104, 240), reply(106, 360)])
        for _ in range(3):
            self.sampler.sample_once()
        self.assertEqual(self.sampler.frame_rate(self.supervisor.status())["state"], "live")
        # A page holding the old run's status sees nothing for the new run.
        old_status = self.supervisor.status()
        self.supervisor.run_id = 8
        self.supervisor.replies.append(reply(50, 0, run_id="8"))
        self.sampler.sample_once()
        self.assertIsNone(self.sampler.frame_rate(old_status))
        result = self.sampler.frame_rate(self.supervisor.status())
        self.assertEqual((result["run_id"], result["state"]), (8, "measuring"))
        self.supervisor.state = "idle"
        self.sampler.sample_once()
        self.supervisor.state = "running"
        self.assertIsNone(self.sampler.frame_rate(self.supervisor.status()))

    def test_run_mismatch_and_foreign_replies_are_ignored(self) -> None:
        self.supervisor.replies.extend(
            [RuntimeRunMismatch("moved on"), reply(100, 0, run_id="6")]
        )
        self.sampler.sample_once()
        self.sampler.sample_once()
        self.assertIsNone(self.sampler.frame_rate(self.supervisor.status()))
        self.assertIn("frame-rate stats reply is for another run", self.logged)

    def test_age_is_computed_when_status_is_answered(self) -> None:
        self.supervisor.replies.append(reply(100, 0))
        self.sampler.sample_once()
        self.now = 107.25
        self.assertEqual(self.sampler.frame_rate(self.supervisor.status())["age_seconds"], 7.25)

    def test_repeated_problems_are_logged_once(self) -> None:
        self.supervisor.replies.extend(
            [RuntimeTimeout("slow"), RuntimeTimeout("slow"), reply(100, 0), RuntimeTimeout("slow")]
        )
        for _ in range(4):
            self.sampler.sample_once()
        self.assertEqual(self.logged, ["frame-rate stats failed: RuntimeTimeout"] * 2)


class PeriodLogTests(unittest.TestCase):
    MATRIX = {
        "led_rows": 64,
        "led_cols": 64,
        "led_chain": 1,
        "led_parallel": 1,
        "led_pwm_bits": 11,
        "led_pwm_lsb_nanoseconds": 130,
        "led_slowdown_gpio": 2,
        "led_brightness": 75,
        "led_scan_mode": 1,
        "led_gpio_mapping": "adafruit-hat-pwm",
    }

    def make_sampler(self, supervisor, records, environments, *, logged=None):
        self.now = 100.0
        supervisor.matrix_settings = dict(self.MATRIX)
        return FrameRateSampler(
            supervisor,
            clock=lambda: self.now,
            wall_clock=lambda: 1_800_000_000 + self.now,
            source_commit="a" * 40,
            environment_probe=lambda: environments.pop(0),
            period_sink=records.append,
            log=(logged if logged is not None else []).append,
        )

    def sample(self, sampler, supervisor, item):
        self.now = item["monotonic_ns"] / NS
        supervisor.replies.append(item)
        sampler.sample_once()

    def test_one_snapshot_per_period_and_self_contained_aggregates(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.extend([snapshot(revision=1), snapshot(revision=2)])
        records: list[dict[str, Any]] = []
        environments = [
            {"temperature_c": 42.0, "throttle_flags": 0},
            {"temperature_c": 43.0, "throttle_flags": 1},
            {"temperature_c": 44.0, "throttle_flags": 2},
        ]
        sampler = self.make_sampler(supervisor, records, environments)

        for item in (
            reply(100, 0, window=1, slowest_ms=20),
            reply(102, 120, window=2, slowest_ms=25),
            reply(104, 240, window=3, slowest_ms=30),
            reply(106, 340, window=4, slowest_ms=25),
            reply(110, 620, window=5, slowest_ms=40),
            reply(112, 740, revision=2, window=6, slowest_ms=35),
            reply(114, 860, revision=2, window=7, slowest_ms=20),
        ):
            self.sample(sampler, supervisor, item)
        sampler.stop()

        self.assertEqual(
            supervisor.snapshot_calls,
            [{"run_id": 7, "timeout": 0.5}, {"run_id": 7, "timeout": 0.5}],
        )
        self.assertEqual(len(records), 2)
        first = records[0]
        self.assertEqual((first["run_id"], first["revision"]), (7, 1))
        self.assertEqual(first["observed_duration_seconds"], 10.0)
        self.assertTrue(first["short"])
        self.assertTrue(first["observed_started_at"].endswith("Z"))
        self.assertEqual(
            set(first["settings"]["structure"]), {"output_backend", "layers"}
        )
        self.assertEqual(first["settings"]["parameters"], {"audio_source": "usb-mic"})
        self.assertEqual(
            first["summary"],
            {
                "visible_layer_count": 2,
                "distinct_projection_count": 3,
                "output_backend": "direct",
                "audio_source": "usb-mic",
                "matrix_settings": {
                    name: self.MATRIX[name]
                    for name in (
                        "led_rows",
                        "led_cols",
                        "led_chain",
                        "led_parallel",
                        "led_pwm_bits",
                        "led_pwm_lsb_nanoseconds",
                        "led_slowdown_gpio",
                        "led_brightness",
                        "led_scan_mode",
                    )
                },
                "source_commit": "a" * 40,
            },
        )
        self.assertEqual(
            first["metrics"],
            {
                "measured_seconds": 6.0,
                "mean_swap_fps": 63.33,
                "mean_unique_content_fps": 63.33,
                "mean_published_content_fps": 63.33,
                "rolling_swap_fps_min": 50.0,
                "rolling_swap_fps_max": 63.33,
                "slowest_frame_ms": 40.0,
            },
        )
        self.assertEqual(
            first["environment"],
            {
                "start": {"temperature_c": 42.0, "throttle_flags": 0},
                "end": {"temperature_c": 43.0, "throttle_flags": 1},
            },
        )
        self.assertIsNone(first["snapshot_error"])
        self.assertEqual(
            records[1]["environment"]["start"],
            first["environment"]["end"],
        )
        self.assertEqual(
            records[1]["environment"]["end"],
            {"temperature_c": 44.0, "throttle_flags": 2},
        )
        self.assertTrue(all(value is None for value in records[1]["metrics"].values()))

    def test_snapshot_mismatch_is_recorded_once_and_never_retried(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.append(snapshot(revision=99))
        records: list[dict[str, Any]] = []
        logged: list[str] = []
        sampler = self.make_sampler(
            supervisor,
            records,
            [
                {"temperature_c": None, "throttle_flags": None},
                {"temperature_c": None, "throttle_flags": None},
            ],
            logged=logged,
        )
        self.sample(sampler, supervisor, reply(100, 0))
        self.sample(sampler, supervisor, reply(104, 240))
        self.sample(sampler, supervisor, reply(106, 360))
        sampler.stop()

        self.assertEqual(len(supervisor.snapshot_calls), 1)
        self.assertEqual(len(records), 1)
        self.assertIsNone(records[0]["settings"]["structure"])
        self.assertIn("another revision", records[0]["snapshot_error"])
        self.assertIsNone(records[0]["summary"]["visible_layer_count"])
        self.assertEqual(len(logged), 1)

    def test_stop_or_repeated_stop_finalizes_once(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.append(snapshot())
        records: list[dict[str, Any]] = []
        sampler = self.make_sampler(
            supervisor,
            records,
            [
                {"temperature_c": 40.0, "throttle_flags": 0},
                {"temperature_c": 41.0, "throttle_flags": 0},
            ],
        )
        self.sample(sampler, supervisor, reply(100, 0))
        sampler.stop()
        sampler.stop()
        self.assertEqual(len(records), 1)

    def test_observed_fft_stop_finalizes_before_sampler_shutdown(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.append(snapshot())
        records: list[dict[str, Any]] = []
        sampler = self.make_sampler(
            supervisor,
            records,
            [
                {"temperature_c": 40.0, "throttle_flags": 0},
                {"temperature_c": 41.0, "throttle_flags": 0},
            ],
        )
        self.sample(sampler, supervisor, reply(100, 0))
        supervisor.state = "idle"
        sampler.sample_once()
        self.assertEqual(len(records), 1)
        sampler.stop()
        self.assertEqual(len(records), 1)

    def test_log_path_appends_across_sampler_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            for run_id in (7, 8):
                supervisor = FakeSupervisor()
                supervisor.run_id = run_id
                supervisor.snapshots.append(
                    snapshot(run_id=str(run_id), revision=1)
                )
                supervisor.replies.append(reply(100, 0, run_id=str(run_id)))
                sampler = FrameRateSampler(
                    supervisor,
                    clock=lambda: 100.0,
                    wall_clock=lambda: 1_800_000_000.0,
                    environment_probe=lambda: {
                        "temperature_c": None,
                        "throttle_flags": None,
                    },
                    log_path=path,
                )
                sampler.sample_once()
                sampler.stop()
            records = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([item["run_id"] for item in records], [7, 8])

    def test_snapshot_probe_and_sink_are_outside_the_sampler_lock(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.append(snapshot())
        lock_checks: list[bool] = []
        records: list[dict[str, Any]] = []
        sampler: FrameRateSampler

        def unlocked() -> None:
            acquired = sampler._lock.acquire(blocking=False)
            lock_checks.append(acquired)
            if acquired:
                sampler._lock.release()

        supervisor.snapshot_hook = unlocked

        def environment():
            unlocked()
            return {"temperature_c": 40.0, "throttle_flags": 0}

        def sink(record):
            unlocked()
            records.append(record)

        self.now = 100.0
        sampler = FrameRateSampler(
            supervisor,
            clock=lambda: self.now,
            wall_clock=lambda: 1_800_000_000,
            environment_probe=environment,
            period_sink=sink,
        )
        supervisor.replies.append(reply(100, 0))
        sampler.sample_once()
        sampler.stop()
        self.assertTrue(lock_checks)
        self.assertTrue(all(lock_checks))
        self.assertEqual(len(records), 1)

    def test_persistent_log_failure_is_not_relogged_each_revision(self) -> None:
        supervisor = FakeSupervisor()
        supervisor.snapshots.extend(
            [snapshot(revision=1), snapshot(revision=2), snapshot(revision=3)]
        )
        environments = [
            {"temperature_c": 40.0 + index, "throttle_flags": 0}
            for index in range(4)
        ]
        logged: list[str] = []
        sink_calls: list[int] = []

        def failing_sink(record):
            sink_calls.append(record["revision"])
            raise OSError("state directory is read-only")

        self.now = 100.0
        sampler = FrameRateSampler(
            supervisor,
            clock=lambda: self.now,
            wall_clock=lambda: 1_800_000_000 + self.now,
            source_commit="a" * 40,
            environment_probe=lambda: environments.pop(0),
            period_sink=failing_sink,
            log=logged.append,
        )
        for revision, at_ns in ((1, 100), (2, 102), (3, 104)):
            self.sample(
                sampler,
                supervisor,
                reply(at_ns, (at_ns - 100) * 60, revision=revision),
            )
        sampler.stop()

        self.assertEqual(sink_calls, [1, 2, 3])
        self.assertEqual(
            logged,
            ["frame-rate log write failed: OSError: state directory is read-only"],
        )


class FrameRateLogTests(unittest.TestCase):
    def test_caps_to_newest_complete_records_and_sets_private_mode(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            store = FrameRateLog(path, cap_bytes=150)
            for index in range(10):
                store.append({"index": index, "padding": "x" * 18})
            content = path.read_bytes()
            records = [json.loads(line) for line in content.splitlines()]
            self.assertLessEqual(len(content), 150)
            self.assertEqual(records[-1]["index"], 9)
            self.assertEqual(
                [item["index"] for item in records],
                list(range(records[0]["index"], 10)),
            )
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_a_partial_tail_is_dropped_before_append(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            path.write_bytes(b'{"old":1}\n{"partial":')
            FrameRateLog(path, cap_bytes=200).append({"new": 2})
            records = [json.loads(line) for line in path.read_bytes().splitlines()]
            self.assertEqual(records, [{"old": 1}, {"new": 2}])


def history_record(index: int = 1) -> dict[str, Any]:
    return {
        "version": 1,
        "kind": "fft_frame_rate_period",
        "run_id": index,
        "revision": index + 10,
        "observed_started_at": f"2026-11-27T12:00:{index:02d}.000Z",
        "observed_ended_at": f"2026-11-27T12:01:{index:02d}.000Z",
        "observed_duration_seconds": 60.0 + index,
        "short": index % 2 == 0,
        "settings": {"structure": {"private": "never public"}},
        "summary": {
            "visible_layer_count": index,
            "distinct_projection_count": 1,
            "output_backend": "direct",
            "audio_source": "usb-mic",
            "matrix_settings": {
                "led_rows": 64,
                "led_cols": 64,
                "led_chain": 1,
                "led_parallel": 1,
                "led_pwm_bits": 11,
                "led_pwm_lsb_nanoseconds": 130,
                "led_slowdown_gpio": 2,
                "led_brightness": 75,
                "led_scan_mode": 1,
            },
            "source_commit": "a" * 40,
            "future_private_summary": "never public",
        },
        "metrics": {
            "measured_seconds": 55.0,
            "mean_swap_fps": 90.0 + index,
            "mean_unique_content_fps": 40.0,
            "mean_published_content_fps": 50.0,
            "rolling_swap_fps_min": 88.0,
            "rolling_swap_fps_max": 94.0,
            "slowest_frame_ms": 18.5,
            "future_private_metric": 123,
        },
        "environment": {"private": True},
        "snapshot_error": "private transport detail",
        "future_private_record": "never public",
    }


class FrameRateHistoryTests(unittest.TestCase):
    def test_returns_newest_first_with_a_strict_public_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            records = [history_record(index) for index in (1, 2, 3)]
            path.write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
            result = FrameRateHistory(path).read(limit=2)

        self.assertEqual(result["version"], 1)
        self.assertEqual(result["ignored_records"], 0)
        self.assertEqual(
            [period["configuration"]["visible_layer_count"] for period in result["periods"]],
            [3, 2],
        )
        self.assertEqual(
            set(result["periods"][0]),
            {
                "observed_started_at",
                "observed_ended_at",
                "observed_duration_seconds",
                "short",
                "configuration",
                "metrics",
            },
        )
        self.assertEqual(
            set(result["periods"][0]["configuration"]),
            {
                "output_backend",
                "audio_source",
                "visible_layer_count",
                "distinct_projection_count",
                "matrix_settings",
                "source_commit",
            },
        )
        encoded = json.dumps(result)
        for private in (
            "environment",
            "snapshot_error",
            "future_private",
            "private transport detail",
        ):
            self.assertNotIn(private, encoded)

    def test_missing_is_empty_and_bad_or_partial_records_are_counted_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            self.assertEqual(
                FrameRateHistory(path).read(),
                {"version": 1, "periods": [], "ignored_records": 0},
            )
            unsupported = {**history_record(2), "version": 99}
            path.write_bytes(
                json.dumps(history_record(1)).encode()
                + b"\n"
                + json.dumps(unsupported).encode()
                + b"\n{not json}\n{\"partial\":"
            )
            result = FrameRateHistory(path).read()

        self.assertEqual(len(result["periods"]), 1)
        self.assertEqual(result["ignored_records"], 3)
        self.assertNotIn("not json", json.dumps(result))

    def test_oversized_file_reads_only_the_bounded_tail(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            latest = (json.dumps(history_record(7)) + "\n").encode()
            prefix = b"x" * 400 + b"\n"
            path.write_bytes(prefix + latest)
            result = FrameRateHistory(path, cap_bytes=len(latest) + 20).read()

        self.assertEqual(len(result["periods"]), 1)
        self.assertEqual(result["periods"][0]["configuration"]["visible_layer_count"], 7)
        self.assertEqual(result["ignored_records"], 1)

    def test_invalid_public_fields_are_not_reflected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "periods.jsonl"
            invalid = history_record(1)
            invalid["summary"]["audio_source"] = "secret-" + "x" * 1000
            path.write_text(json.dumps(invalid) + "\n", encoding="utf-8")
            result = FrameRateHistory(path).read()
        self.assertEqual(result, {"version": 1, "periods": [], "ignored_records": 1})
        self.assertNotIn("secret", json.dumps(result))

    def test_limits_and_real_read_errors_are_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with self.assertRaises(FrameRateHistoryError) as caught:
                FrameRateHistory(path).read()
            self.assertEqual(str(caught.exception), "frame-rate history is unavailable")
        for limit in (0, -1, True, MAX_FRAME_RATE_HISTORY_RECORDS + 1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                FrameRateHistory("unused").read(limit=limit)


class EnvironmentProbeTests(unittest.TestCase):
    def test_parses_values_and_keeps_each_failure_null(self) -> None:
        replies = [
            SimpleNamespace(returncode=0, stdout="temp=47.2'C\n"),
            SimpleNamespace(returncode=0, stdout="throttled=0x50005\n"),
        ]
        self.assertEqual(
            read_pi_environment(run=lambda *a, **k: replies.pop(0)),
            {"temperature_c": 47.2, "throttle_flags": 0x50005},
        )

        def unavailable(*_args, **_kwargs):
            raise FileNotFoundError

        self.assertEqual(
            read_pi_environment(run=unavailable),
            {"temperature_c": None, "throttle_flags": None},
        )


class SingleCallerTests(unittest.TestCase):
    """Criterion 1: only the sampler sends ``stats`` (D-003/D-010)."""

    def test_only_the_sampler_calls_runtime_stats(self) -> None:
        package = Path(__file__).resolve().parent.parent / "matrix_controller"
        callers = {}
        literals = {}
        for path in sorted(package.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            callers[path.name] = text.count(".runtime_stats(")
            literals[path.name] = text.count('"stats"') + text.count("'stats'")
        self.assertEqual({name for name, count in callers.items() if count}, {"frame_rate.py"})
        self.assertEqual({name for name, count in literals.items() if count}, {"supervisor.py"})


class SamplerThreadTests(unittest.TestCase):
    def test_thread_survives_errors_and_stops_promptly(self) -> None:
        sampled = threading.Event()

        class Flaky(FakeSupervisor):
            def __init__(self) -> None:
                super().__init__()
                self.status_calls = 0

            def status(self):
                self.status_calls += 1
                if self.status_calls == 1:
                    raise RuntimeError("boom")
                sampled.set()
                return {"state": "idle", "run_id": 1, "runtime_control": None}

        supervisor = Flaky()
        logged: list[str] = []
        sampler = FrameRateSampler(supervisor, interval=0.01, log=logged.append)
        sampler.start()
        try:
            self.assertTrue(sampled.wait(2))
        finally:
            started = time.monotonic()
            sampler.stop()
            self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(logged, ["frame-rate sampler error: RuntimeError: boom"])
        self.assertIsNone(sampler._thread)


if __name__ == "__main__":
    unittest.main()
