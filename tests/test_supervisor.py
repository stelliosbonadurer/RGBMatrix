"""Process-policy tests using fake children instead of matrix hardware."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import (
    LAUNCH_STRUCTURE_ENVIRONMENT,
    MAX_LAUNCH_STRUCTURE_BYTES,
    PROGRAM_CONFIG_ENVIRONMENT,
    RuntimeControlClient,
    RuntimeEndpoint,
    RuntimeNotReady,
    RuntimeRunMismatch,
)
from matrix_controller.schema import ValidationError
from matrix_controller.supervisor import (
    STRUCTURE_SET_TIMEOUT_SECONDS,
    VisualizationSupervisor,
)


class FakeProcess:
    def __init__(self, pid: int):
        self.pid = pid
        self.returncode: int | None = None
        self.wait_calls: list[float | None] = []
        self.timeout_once = False
        self.timeout_always = False

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        if (self.timeout_once or self.timeout_always) and self.returncode is None:
            self.timeout_once = False
            raise subprocess.TimeoutExpired("fake", timeout)
        if self.returncode is None:
            raise AssertionError("test signaler did not stop fake process")
        return self.returncode


class FakeProcessFactory:
    def __init__(self):
        self.processes: list[FakeProcess] = []
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> FakeProcess:
        process = FakeProcess(1000 + len(self.processes))
        self.processes.append(process)
        self.calls.append((list(argv), kwargs))
        return process


class SupervisorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.factory = FakeProcessFactory()
        self.signals: list[tuple[int, int]] = []

        def signal_group(group_id: int, signum: int) -> None:
            self.signals.append((group_id, signum))
            process = next(item for item in self.factory.processes if item.pid == group_id)
            process.returncode = 0 if signum == signal.SIGTERM else -signum

        self.supervisor = VisualizationSupervisor(
            build_default_registry(),
            python_executable="/fixed/python",
            command_prefix=("sudo", "-n", "-E"),
            process_factory=self.factory,
            group_signaler=signal_group,
            process_group_lookup=lambda pid: pid,
            clock=lambda: 123.5,
        )

    def tearDown(self) -> None:
        # FFT launches now own a Unix listener in addition to the fake process.
        # Reap both so individual tests cannot leak descriptors into later cases.
        try:
            self.supervisor.stop()
        except RuntimeError:
            pass

    def test_start_passes_vector_and_service_safety_options(self) -> None:
        result = self.supervisor.start("fft", {"audio_source": "bluetooth"})
        argv, kwargs = self.factory.calls[0]
        self.assertEqual(argv[:4], ["sudo", "-n", "-E", "/fixed/python"])
        self.assertEqual(result.parameters["audio_source"], "bluetooth")
        self.assertTrue(kwargs["start_new_session"])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(self.supervisor.status()["state"], "running")

    def test_fft_launch_always_passes_the_analysis_window(self) -> None:
        # fft-analysis-window D-001/D-009: the managed launch names the window, so
        # the child never falls back to a settings file's block size.
        self.supervisor.start("fft")
        argv, _ = self.factory.calls[-1]
        self.assertEqual(argv[argv.index("--analysis-window") + 1], "512")
        result = self.supervisor.start("fft", {"analysis_window": 4096})
        argv, _ = self.factory.calls[-1]
        self.assertEqual(argv[argv.index("--analysis-window") + 1], "4096")
        self.assertEqual(result.parameters["analysis_window"], 4096)
        calls = len(self.factory.calls)
        with self.assertRaises(ValidationError):
            self.supervisor.start("fft", {"analysis_window": 1000})
        self.assertEqual(len(self.factory.calls), calls)

    def test_switch_stops_and_reaps_old_child_before_new_start(self) -> None:
        first = self.supervisor.start("fft")
        second = self.supervisor.start("sorts", {"mode": "single"})
        self.assertEqual(self.signals, [(first.pid, signal.SIGTERM)])
        self.assertEqual(len(self.factory.processes), 2)
        self.assertEqual(self.factory.processes[0].wait_calls, [5.0])
        self.assertEqual(second.run_id, first.run_id + 1)
        self.assertEqual(self.supervisor.status()["visualization_id"], "sorts")

    def test_stop_run_leaves_a_replacement_running(self) -> None:
        watcher = self.supervisor.start("network_watcher")
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.stop_run("network_watcher", watcher.run_id + 1)
        fft = self.supervisor.start("fft")
        for run_id in (watcher.run_id, fft.run_id):
            with self.assertRaises(RuntimeRunMismatch):
                self.supervisor.stop_run("network_watcher", run_id)
        self.assertEqual(self.supervisor.status()["pid"], fft.pid)
        again = self.supervisor.start("network_watcher")
        self.assertEqual(self.supervisor.stop_run("network_watcher", str(again.run_id))["state"], "idle")
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.stop_run("network_watcher", again.run_id)

    def test_only_if_refuses_a_launch_without_touching_the_running_one(self) -> None:
        running = self.supervisor.start("fft")
        seen = []
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.start("sorts", only_if=lambda status: seen.append(status["run_id"]))
        self.assertEqual((seen, self.signals), ([running.run_id], []))
        self.assertEqual(self.supervisor.start("sorts", only_if=lambda status: True).run_id, running.run_id + 1)

    def test_invalid_switch_keeps_current_child_running(self) -> None:
        running = self.supervisor.start("fft")
        with self.assertRaises(ValidationError):
            self.supervisor.start("sorts", {"mode": "../../bin/sh"})
        status = self.supervisor.status()
        self.assertEqual(status["pid"], running.pid)
        self.assertEqual(self.signals, [])

    def test_launch_structure_reaches_child_environment_compactly(self) -> None:
        structure = {"output_backend": "direct", "layers": []}
        with unittest.mock.patch.dict(
            os.environ, {LAUNCH_STRUCTURE_ENVIRONMENT: "inherited"}
        ):
            self.supervisor.start("fft", {}, structure=structure)
            self.supervisor.start("fft", {})
        with_structure = self.factory.calls[0][1]["env"]
        without = self.factory.calls[1][1]["env"]
        self.assertEqual(
            with_structure[LAUNCH_STRUCTURE_ENVIRONMENT],
            '{"output_backend":"direct","layers":[]}',
        )
        # Never inherited from the service's own environment.
        self.assertNotIn(LAUNCH_STRUCTURE_ENVIRONMENT, without)

    def test_program_config_override_reaches_only_its_program(self) -> None:
        """M4b criterion 4: the store's override, never an inherited value."""

        reads: list[str] = []
        files = {"render": (3, {"node_size": 2})}

        def launch_files(visualization_id: str):
            reads.append(visualization_id)
            return files

        supervisor = VisualizationSupervisor(
            build_default_registry(),
            python_executable="/fixed/python",
            process_factory=self.factory,
            group_signaler=lambda group, signum: setattr(
                next(p for p in self.factory.processes if p.pid == group), "returncode", 0
            ),
            process_group_lookup=lambda pid: pid,
            program_files=launch_files,
        )
        self.addCleanup(supervisor.stop)
        with unittest.mock.patch.dict(os.environ, {PROGRAM_CONFIG_ENVIRONMENT: "inherited"}):
            supervisor.start("graph_traversal")
            self.assertEqual(supervisor.status()["program_files"], {"render": 3})
            supervisor.start("sorts")
            self.assertEqual(supervisor.status()["program_files"], {})
            files = {"render": (None, None)}  # an unusable saved file
            supervisor.start("graph_traversal")
            self.assertEqual(supervisor.status()["program_files"], {"render": None})
            files = {"render": (0, None)}  # no saved file
            supervisor.start("graph_traversal")
            self.assertEqual(supervisor.status()["program_files"], {"render": 0})
        environments = [kwargs["env"] for _argv, kwargs in self.factory.calls]
        self.assertEqual(environments[0][PROGRAM_CONFIG_ENVIRONMENT], '{"node_size":2}')
        for environment in environments[1:]:
            self.assertNotIn(PROGRAM_CONFIG_ENVIRONMENT, environment)
        # Only programs with a registered file read the store.
        self.assertEqual(reads, ["graph_traversal"] * 3)
        supervisor.stop()
        self.assertEqual(supervisor.status()["program_files"], {})

    def test_without_a_store_programs_read_their_tracked_file(self) -> None:
        with unittest.mock.patch.dict(os.environ, {PROGRAM_CONFIG_ENVIRONMENT: "inherited"}):
            self.supervisor.start("graph_traversal")
        self.assertNotIn(PROGRAM_CONFIG_ENVIRONMENT, self.factory.calls[0][1]["env"])
        self.assertEqual(self.supervisor.status()["program_files"], {"render": 0})

    def test_bad_launch_structure_keeps_current_child_running(self) -> None:
        self.supervisor.start("fft", {})
        cases = (
            ("sorts", {"layers": []}, "does not accept a launch structure"),
            # Live control without a layer structure (cellular-automata M3 review).
            ("cellular_automata", {"layers": []}, "does not accept a launch structure"),
            ("fft", ["layers"], "must be a JSON object"),
            ("fft", {"bad": float("nan")}, "plain JSON"),
            ("fft", {"pad": "x" * MAX_LAUNCH_STRUCTURE_BYTES}, "at most"),
        )
        for visualization_id, structure, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(
                ValidationError, message
            ):
                self.supervisor.start(visualization_id, {}, structure=structure)
        self.assertEqual(len(self.factory.calls), 1)
        self.assertEqual(self.signals, [])
        self.assertEqual(self.supervisor.status()["state"], "running")

    def test_stop_is_idempotent(self) -> None:
        running = self.supervisor.start("fft")
        first_status = self.supervisor.stop()
        second_status = self.supervisor.stop()
        self.assertEqual(self.signals, [(running.pid, signal.SIGTERM)])
        self.assertEqual(first_status["state"], "idle")
        self.assertEqual(second_status["state"], "idle")

    def test_timeout_escalates_to_sigkill(self) -> None:
        running = self.supervisor.start("fft")
        process = self.factory.processes[0]
        process.timeout_once = True

        def ignore_term(group_id: int, signum: int) -> None:
            self.signals.append((group_id, signum))
            if signum == signal.SIGKILL:
                process.returncode = -signal.SIGKILL

        self.supervisor._group_signaler = ignore_term
        self.supervisor.stop()
        self.assertEqual(
            self.signals,
            [(running.pid, signal.SIGTERM), (running.pid, signal.SIGKILL)],
        )

    def test_natural_failure_is_reconciled_and_bounded(self) -> None:
        self.supervisor.start("fft")
        self.factory.processes[0].returncode = 7
        status = self.supervisor.status()
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["last_exit_code"], 7)
        self.assertLessEqual(len(status["last_error"]), 500)

    def test_launches_take_matrix_values_from_the_shared_settings(self) -> None:
        # web-control-refactor D-035: every launch, the boot display included,
        # reads the provider; status reports the values this run used.
        stored = build_default_registry().get("sorts").validate_matrix_values(None)
        stored["led_brightness"] = 40
        reads: list[int] = []

        def provider() -> dict:
            reads.append(1)
            return dict(stored)

        self.supervisor._matrix_settings = provider
        self.supervisor.start("system_info")
        argv, _kwargs = self.factory.calls[0]
        self.assertEqual(argv[argv.index("--led-brightness") + 1], "40")
        self.assertEqual(self.supervisor.status()["matrix_settings"], stored)
        stored["led_brightness"] = 70
        self.supervisor.start("sorts")
        argv, _kwargs = self.factory.calls[1]
        self.assertEqual(argv[argv.index("--led-brightness") + 1], "70")
        self.assertEqual(len(reads), 2)
        self.supervisor.stop()
        self.assertEqual(self.supervisor.status()["matrix_settings"], {})

    def test_without_a_provider_launches_use_the_code_defaults(self) -> None:
        self.supervisor.start("sorts")
        argv, _kwargs = self.factory.calls[0]
        self.assertEqual(argv[argv.index("--led-gpio-mapping") + 1], "adafruit-hat")

    def test_an_incomplete_provider_value_set_refuses_the_launch(self) -> None:
        self.supervisor._matrix_settings = lambda: {"led_rows": 64}
        with self.assertRaisesRegex(ValidationError, "missing matrix settings"):
            self.supervisor.start("sorts")
        self.assertEqual(self.factory.calls, [])

    def test_last_visualization_survives_stop_and_failure(self) -> None:
        status = self.supervisor.status()
        self.assertIsNone(status["last_visualization_id"])
        self.supervisor.start("sorts")
        self.factory.processes[0].returncode = 3
        failed = self.supervisor.status()
        self.assertEqual(failed["state"], "failed")
        self.assertIsNone(failed["visualization_id"])
        self.assertEqual(failed["last_visualization_id"], "sorts")
        self.supervisor.stop()
        self.assertEqual(self.supervisor.status()["last_visualization_id"], "sorts")

    def test_a_spawn_failure_is_reported_against_the_new_program(self) -> None:
        # Review finding 1: the pages read last_visualization_id to place a failure.
        self.supervisor.start("graph_traversal")

        def refuse(*_args, **_kwargs):
            raise FileNotFoundError("no interpreter")

        self.supervisor._process_factory = refuse
        with self.assertRaisesRegex(RuntimeError, "launch failed"):
            self.supervisor.start("sorts")
        status = self.supervisor.status()
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["last_visualization_id"], "sorts")

    def test_unreaped_child_is_retained_as_owner(self) -> None:
        running = self.supervisor.start("fft")
        process = self.factory.processes[0]
        process.timeout_always = True

        def ignore_all_signals(group_id: int, signum: int) -> None:
            self.signals.append((group_id, signum))

        self.supervisor._group_signaler = ignore_all_signals
        with self.assertRaisesRegex(RuntimeError, "did not exit"):
            self.supervisor.stop()

        status = self.supervisor.status()
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["pid"], running.pid)


    # fft-live-fps D-010/D-013: ``stats`` has one path, and it never waits.

    def test_stats_cannot_go_through_the_generic_request(self) -> None:
        self.supervisor.start("fft")
        with self.assertRaisesRegex(ValueError, "runtime_stats"):
            self.supervisor.runtime_request("stats", {})

    def test_only_structure_set_gets_the_long_compile_timeout(self) -> None:
        structure = {
            "operation": "action",
            "action": "structure.set",
            "args": {"output_backend": "direct", "layers": []},
        }
        with unittest.mock.patch.object(
            self.supervisor, "_runtime_request", return_value={"revision": 1}
        ) as request:
            self.supervisor.runtime_command(structure, run_id=7, expected_revision=0)
        request.assert_called_once_with(
            "command",
            {"command": structure, "expected_revision": 0},
            run_id=7,
            timeout=STRUCTURE_SET_TIMEOUT_SECONDS,
        )

        other = {"operation": "action", "action": "dynamic.reseed", "args": {}}
        with unittest.mock.patch.object(
            self.supervisor, "_runtime_request", return_value={"revision": 2}
        ) as request:
            self.supervisor.runtime_command(other, run_id=7)
        request.assert_called_once_with(
            "command", {"command": other}, run_id=7, timeout=None
        )

        with unittest.mock.patch.object(
            self.supervisor, "_runtime_request", return_value={"revision": 3}
        ) as request:
            self.supervisor.runtime_command(structure, run_id=7, timeout=2.0)
        request.assert_called_once_with(
            "command", {"command": structure}, run_id=7, timeout=2.0
        )

    def test_runtime_stats_refuses_at_once_before_the_child_connects(self) -> None:
        running = self.supervisor.start("fft")
        started = time.monotonic()
        with self.assertRaises(RuntimeNotReady):
            self.supervisor.runtime_stats(run_id=running.run_id, timeout=1.0)
        self.assertLess(time.monotonic() - started, 0.1)

    def test_runtime_stats_reaches_a_connected_child(self) -> None:
        running = self.supervisor.start("fft")
        if not self.supervisor.status()["runtime_control"]["available"]:
            self.skipTest("Unix-domain sockets unavailable")
        environment = self.factory.calls[0][1]["env"]
        endpoint = RuntimeEndpoint(
            Path(environment["RGB_MATRIX_RUNTIME_SOCKET"]),
            environment["RGB_MATRIX_RUN_ID"],
            environment["RGB_MATRIX_RUNTIME_TOKEN"],
        )
        operations: list[str] = []
        stop = threading.Event()

        def handler(operation: str, _payload: Any) -> dict[str, Any]:
            operations.append(operation)
            return {"swap_frames": 3}

        thread = threading.Thread(
            target=RuntimeControlClient(endpoint).serve,
            args=(handler,),
            kwargs={"stop_event": stop},
            daemon=True,
        )
        thread.start()
        try:
            deadline = time.monotonic() + 1
            result = None
            while result is None and time.monotonic() < deadline:
                try:
                    result = self.supervisor.runtime_stats(run_id=running.run_id, timeout=1.0)
                except RuntimeNotReady:
                    time.sleep(0.01)
            self.assertEqual(result, {"swap_frames": 3})
            self.assertEqual(operations, ["stats"])
        finally:
            stop.set()
            self.supervisor.stop()
            thread.join(timeout=1)


    # fft-frequency-projection D-016: ``levels`` fails fast like ``stats``.

    def test_runtime_colors_fails_fast_and_checks_the_run_too(self) -> None:
        running = self.supervisor.start("fft")
        started = time.monotonic()
        with self.assertRaises(RuntimeNotReady):
            self.supervisor.runtime_colors(run_id=running.run_id)
        self.assertLess(time.monotonic() - started, 0.1)
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.runtime_colors({"do": "home"}, run_id=running.run_id + 1)

    def test_runtime_levels_refuses_at_once_before_the_child_connects(self) -> None:
        running = self.supervisor.start("fft")
        started = time.monotonic()
        with self.assertRaises(RuntimeNotReady):
            self.supervisor.runtime_levels("bars", run_id=running.run_id, timeout=1.0)
        self.assertLess(time.monotonic() - started, 0.1)

    def test_runtime_levels_checks_the_run(self) -> None:
        running = self.supervisor.start("fft")
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.runtime_levels("bars", run_id=running.run_id + 1)
        with self.assertRaises(RuntimeRunMismatch):
            self.supervisor.runtime_noise(run_id=running.run_id + 1)
        with self.assertRaises(RuntimeNotReady):  # at once, before the child connects
            self.supervisor.runtime_noise(run_id=running.run_id)

    def test_runtime_levels_reaches_a_connected_child(self) -> None:
        running = self.supervisor.start("fft")
        if not self.supervisor.status()["runtime_control"]["available"]:
            self.skipTest("Unix-domain sockets unavailable")
        environment = self.factory.calls[0][1]["env"]
        endpoint = RuntimeEndpoint(
            Path(environment["RGB_MATRIX_RUNTIME_SOCKET"]),
            environment["RGB_MATRIX_RUN_ID"],
            environment["RGB_MATRIX_RUNTIME_TOKEN"],
        )
        requests: list[tuple[str, Any]] = []
        stop = threading.Event()

        def handler(operation: str, payload: Any) -> dict[str, Any]:
            requests.append((operation, payload))
            return {"layer_id": "bars", "frames": 2, "bars": [None]}

        thread = threading.Thread(
            target=RuntimeControlClient(endpoint).serve,
            args=(handler,),
            kwargs={"stop_event": stop},
            daemon=True,
        )
        thread.start()
        try:
            deadline = time.monotonic() + 1
            result = None
            while result is None and time.monotonic() < deadline:
                try:
                    result = self.supervisor.runtime_levels("bars", run_id=running.run_id)
                except RuntimeNotReady:
                    time.sleep(0.01)
            self.assertEqual(result, {"layer_id": "bars", "frames": 2, "bars": [None]})
            self.supervisor.runtime_noise(run_id=running.run_id)
            self.assertEqual(requests, [("levels", {"layer_id": "bars"}), ("noise", {})])
        finally:
            stop.set()
            self.supervisor.stop()
            thread.join(timeout=1)

if __name__ == "__main__":
    unittest.main()
