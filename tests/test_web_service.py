"""HTTP contract tests with an injected supervisor and no subprocesses."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import tempfile
import socket
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from matrix_controller.bluetooth import (
    BluetoothController,
    BluetoothDevice,
    FakeBluetoothBackend,
)
from matrix_controller.matrix_settings import MatrixSettingsStore, config_matrix_values
from matrix_controller.controller_config import ControllerConfig
from matrix_controller.frame_rate import FrameRateHistoryError
from matrix_controller.host_allowlist import allowed_host_names
from matrix_controller.presets import MAX_PRESETS, PresetStore
from matrix_controller.program_files import ProgramFileStore
from matrix_controller.registry import build_default_registry
from matrix_controller.supervisor import VisualizationSupervisor
from matrix_controller.runtime_transport import (
    MAX_LAUNCH_STRUCTURE_BYTES,
    PROGRAM_CONFIG_ENVIRONMENT,
    RuntimeNotReady,
    RuntimeRemoteError,
    RuntimeRunMismatch,
)
from matrix_controller.web_service import (
    FRAME_RATE_HISTORY_PATH,
    MAX_RUNTIME_CHANGES,
    PAGE_CONTENT_SECURITY_POLICY,
    PROGRAM_PAGE_CONNECT_HOSTS,
    PROGRAM_PAGE_IMAGE_HOSTS,
    STATIC_ASSETS,
    _is_loopback_address,
    _source_commit,
    allowed_hosts_for_config,
    build_parser,
    build_handler,
    validate_launch_structure,
)
from matrix_controller.pairing import PairingManager

FFT_CATALOG_PATH = (
    Path(__file__).resolve().parent.parent
    / "matrix_controller" / "static" / "fft_catalog.json"
)


class FrameRateStartupTests(unittest.TestCase):
    def test_source_commit_is_full_normalized_head_or_null(self) -> None:
        calls = []

        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            return SimpleNamespace(returncode=0, stdout="A" * 40 + "\n")

        root = Path("/checkout")
        self.assertEqual(_source_commit(root, run=run), "a" * 40)
        self.assertEqual(
            calls[0][0],
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
        )
        self.assertIsNone(
            _source_commit(
                root,
                run=lambda *a, **k: SimpleNamespace(returncode=1, stdout=""),
            )
        )
        self.assertIsNone(
            _source_commit(
                root,
                run=lambda *a, **k: SimpleNamespace(returncode=0, stdout="not-a-sha"),
            )
        )

    def test_frame_rate_log_path_can_be_overridden(self) -> None:
        args = build_parser().parse_args(["--frame-rate-log-file", "/tmp/fps.jsonl"])
        self.assertEqual(args.frame_rate_log_file, Path("/tmp/fps.jsonl"))


class FakeSupervisor:
    def __init__(self):
        self.started: list[tuple[str, dict]] = []
        self.start_kwargs: list[dict] = []
        self.stop_count = 0
        self.runtime_commands: list[dict] = []
        self.levels_requests: list[tuple] = []
        self.colors_requests: list[tuple] = []
        self.runtime = {
            "protocol_version": 1,
            "supported": True,
            "connected": True,
            "run_id": 1,
            "visualization_id": "fft",
            "revision": 4,
            "state": {"visualizer": {"gradient": False}},
            "controls": [
                {
                    "id": "visualizer.gradient",
                    "path": "visualizer.gradient",
                    "label": "Gradient",
                    "type": "boolean",
                    "group": "visualizer",
                    "value": False,
                },
                {
                    "id": "dynamic.reseed",
                    "type": "action",
                    "action": "dynamic.reseed",
                    "group": "theme",
                    "label": "Reseed",
                },
            ],
        }

    def list_visualizations(self):
        return [{"id": "fft", "name": "Evolvi Music", "parameters": []}]

    def status(self):
        return {"state": "idle", "visualization_id": None}

    def start(self, visualization_id, parameters, **kwargs):
        self.started.append((visualization_id, parameters))
        self.start_kwargs.append(kwargs)
        return SimpleNamespace(
            visualization_id=visualization_id,
            parameters=parameters,
            pid=42,
            run_id=1,
        )

    def stop(self):
        self.stop_count += 1
        return self.status()

    def runtime_snapshot(self):
        return self.runtime

    def runtime_command(self, command, **_kwargs):
        self.runtime_commands.append(command)
        if self.runtime_error is not None:
            raise self.runtime_error
        self.runtime["revision"] += 1
        return self.runtime

    runtime_error: Exception | None = None

    def runtime_levels(self, layer_id, *, run_id=None):
        self.levels_requests.append((layer_id, run_id))
        if self.levels_error is not None:
            raise self.levels_error
        return {"layer_id": layer_id, "frames": 3, "bars": [None, {"peak": -50.0, "mean": -61.5}]}

    levels_error: Exception | None = None

    def runtime_colors(self, command=None, *, run_id=None):
        self.colors_requests.append((command, run_id))
        if self.levels_error is not None:
            raise self.levels_error
        return {"source": "map", "look": {}}


class FakeNetworkClient:
    def __init__(self):
        self.requests = []

    def request(self, operation, *, payload=None, token=None):
        self.requests.append((operation, payload, token))
        if operation == "status":
            return {"mode": "lan", "state": "lan_connected", "ipv4": "10.0.0.9"}
        if operation == "provision":
            return {"job_id": "job-1", "state": "scheduled"}
        return {}


class FakeFrameRateHistory:
    def __init__(self) -> None:
        self.calls: list[int] = []
        self.error: Exception | None = None

    def read(self, limit=50):
        self.calls.append(limit)
        if self.error is not None:
            raise self.error
        return {
            "version": 1,
            "periods": [
                {
                    "observed_started_at": "2026-11-27T12:00:00.000Z",
                    "observed_ended_at": "2026-11-27T12:01:00.000Z",
                    "observed_duration_seconds": 60.0,
                    "short": False,
                    "configuration": {},
                    "metrics": {},
                }
            ],
            "ignored_records": 0,
        }


class WebServiceTests(unittest.TestCase):
    def test_loopback_address_detection_supports_ipv4_ipv6_and_mapped_ipv4(self) -> None:
        self.assertTrue(_is_loopback_address("127.0.0.1"))
        self.assertTrue(_is_loopback_address("::1"))
        self.assertTrue(_is_loopback_address("::ffff:127.0.0.1"))
        self.assertFalse(_is_loopback_address("192.168.1.143"))
        self.assertFalse(_is_loopback_address("not-an-address"))

    def setUp(self) -> None:
        self.supervisor = FakeSupervisor()
        self.network = FakeNetworkClient()
        self.history = FakeFrameRateHistory()
        self.pairing = PairingManager(
            "012345",
            token_factory=lambda: "temporary-session-token-with-128-bits",
        )
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=self.network,
                pairing_manager=self.pairing,
                frame_rate_history=self.history,
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(
        self,
        path: str,
        *,
        payload=None,
        token: str | None = None,
        method=None,
        headers: dict[str, str] | None = None,
        include_headers: bool = False,
    ):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self.base_url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if token is not None:
            request.add_header("Authorization", f"Bearer {token}")
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        with urllib.request.urlopen(request, timeout=2) as response:
            body = json.load(response)
            if include_headers:
                return response.status, body, response.headers
            return response.status, body

    def request_raw(self, path: str):
        with urllib.request.urlopen(self.base_url + path, timeout=2) as response:
            return response.status, response.headers, response.read().decode("utf-8")

    def status_of(self, path: str) -> int:
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=2) as response:
                return response.status
        except urllib.error.HTTPError as error:
            error.close()
            return error.code

    def test_home_program_and_telemetry_pages_use_the_page_policy(self) -> None:
        status, headers, body = self.request_raw("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/html")
        self.assertIn('id="program-list"', body)
        self.assertIn('id="matrix-settings"', body)
        self.assertIn('src="/static/js/home.js"', body)
        self.assertIn('href="/telemetry"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

        # The fake registry lists only fft (D-033: any registered ID, nothing else).
        status, headers, body = self.request_raw("/programs/fft")
        self.assertEqual(status, 200)
        self.assertIn('id="bottom-action"', body)
        self.assertIn('id="top-action"', body)
        self.assertIn('src="/static/js/program.js"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

        status, headers, body = self.request_raw("/telemetry")
        self.assertEqual(status, 200)
        self.assertIn('id="history-list"', body)
        self.assertIn('id="history-refresh"', body)
        self.assertIn('src="/static/js/telemetry.js"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

        # fft-authoring-workflow D-012/D-036: the library page links back to Evolvi Music.
        status, headers, body = self.request_raw("/fft-library")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/html")
        self.assertIn('src="/static/js/fft_library.js"', body)
        self.assertIn('href="/programs/fft"', body)
        self.assertIn('id="library-presets"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

        status, headers, body = self.request_raw("/library")
        self.assertEqual(status, 200)
        self.assertIn('src="/static/js/library.js"', body)
        self.assertIn('href="/programs/fft"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

        # ADR-0016: steering has its own page.
        status, headers, body = self.request_raw("/color-driver")
        self.assertEqual(status, 200)
        self.assertIn('src="/static/js/color_driver.js"', body)
        self.assertIn('href="/programs/fft"', body)
        self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)

    def test_unknown_programs_and_retired_pages_are_not_found(self) -> None:
        for path in (
            "/programs/sorts",  # real, but not in this fake registry
            "/programs/",
            "/programs/fft/",
            "/programs/fft/extra",
            "/programs/..%2Ffft",
            "/programs/FFT",
            "/config/fft",
            "/static/control.js",
            "/static/control.css",
            "/static/fft-config.js",
            "/static/home.html",
            "/static/js/../app.css",
            "/static/js/",
            "/telemetry/",
            "/fft-library/",
            "/library/",
            "/color-driver/",
            "/static/fft_library.html",
            "/index.html",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.status_of(path), 404)

    def test_every_asset_has_its_type_and_no_store(self) -> None:
        for path, (_filename, content_type) in STATIC_ASSETS.items():
            with self.subTest(path=path):
                status, headers, body = self.request_raw(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], content_type)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertTrue(body)

    def test_pairing_status_reports_whether_pairing_is_required(self) -> None:
        status, body = self.request("/api/v1/pairing/status")
        self.assertEqual(status, 200)
        self.assertFalse(body["authorized"])
        self.assertTrue(body["pairing_required"])

    def test_read_endpoints_do_not_require_token(self) -> None:
        status, body = self.request("/api/v1/visualizations")
        self.assertEqual(status, 200)
        self.assertEqual(body["visualizations"][0]["id"], "fft")

        status, history = self.request(FRAME_RATE_HISTORY_PATH)
        self.assertEqual(status, 200)
        self.assertEqual(history["version"], 1)
        self.assertEqual(self.history.calls, [50])

    def test_frame_rate_history_accepts_one_bounded_limit(self) -> None:
        status, body = self.request(f"{FRAME_RATE_HISTORY_PATH}?limit=7")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["periods"]), 1)
        self.assertEqual(self.history.calls, [7])

        for query in (
            "limit=0",
            "limit=101",
            "limit=1.5",
            "limit=",
            "limit=1&limit=2",
            "other=1",
            "limit=2&other=1",
        ):
            with self.subTest(query=query), self.assertRaises(
                urllib.error.HTTPError
            ) as caught:
                self.request(f"{FRAME_RATE_HISTORY_PATH}?{query}")
            self.assertEqual(caught.exception.code, 400)
            self.assertEqual(
                json.load(caught.exception),
                {"error": "limit must be one integer from 1 through 100"},
            )
            caught.exception.close()
        self.assertEqual(self.history.calls, [7])

    def test_frame_rate_history_read_failure_is_generic(self) -> None:
        self.history.error = FrameRateHistoryError("private path and parser detail")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(FRAME_RATE_HISTORY_PATH)
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(
            json.load(caught.exception),
            {"error": "frame-rate history is unavailable"},
        )
        caught.exception.close()

    def test_run_requires_token_and_uses_structured_body(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(
                "/api/v1/run",
                payload={"visualization_id": "fft", "parameters": {}},
            )
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

        status, body = self.request(
            "/api/v1/run",
            payload={"visualization_id": "fft", "parameters": {"audio_source": "bluetooth"}},
            token="secret-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["pid"], 42)
        self.assertEqual(self.supervisor.started, [("fft", {"audio_source": "bluetooth"})])

    def test_run_forwards_a_bounded_launch_structure(self) -> None:
        document = self._structure_document()
        status, _body = self.request(
            "/api/v1/run",
            payload={
                "visualization_id": "fft",
                "parameters": {},
                "structure": document,
            },
            token="secret-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.supervisor.start_kwargs[-1], {"structure": document})

        # Without a structure the supervisor sees the original call shape.
        self.request(
            "/api/v1/run",
            payload={"visualization_id": "fft", "parameters": {}},
            token="secret-token",
        )
        self.assertEqual(self.supervisor.start_kwargs[-1], {})

    def test_run_rejects_bad_structure_shape_before_supervisor(self) -> None:
        too_many = {"layers": [{} for _ in range(MAX_RUNTIME_CHANGES + 1)]}
        too_deep: dict = {}
        node = too_deep
        for _ in range(10):
            node["x"] = {}
            node = node["x"]
        for payload in (
            {"visualization_id": "fft", "structure": ["layers"]},
            {"visualization_id": "fft", "structure": too_many},
            {"visualization_id": "fft", "structure": too_deep},
            {"visualization_id": "fft", "structur": {}},
        ):
            with self.subTest(payload=str(payload)[:40]), self.assertRaises(
                urllib.error.HTTPError
            ) as caught:
                self.request("/api/v1/run", payload=payload, token="secret-token")
            self.assertEqual(caught.exception.code, 400)
            caught.exception.close()
        self.assertEqual(self.supervisor.started, [])

    def test_runtime_snapshot_requires_control_authentication(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/v1/runtime")
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

        status, body = self.request("/api/v1/runtime", token="secret-token")
        self.assertEqual(status, 200)
        self.assertEqual(body["visualization_id"], "fft")
        self.assertEqual(body["controls"][0]["path"], "visualizer.gradient")

    # fft-frequency-projection D-016 (M6 criterion 6).

    def test_runtime_levels_requires_control_authentication(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/v1/runtime/levels?run_id=1&layer_id=bars")
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()
        self.assertEqual(self.supervisor.levels_requests, [])

    def test_runtime_levels_relays_one_layer(self) -> None:
        status, body = self.request(
            "/api/v1/runtime/levels?run_id=1&layer_id=bass%20layer", token="secret-token"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["frames"], 3)
        self.assertEqual(body["bars"], [None, {"peak": -50.0, "mean": -61.5}])
        self.assertEqual(self.supervisor.levels_requests, [("bass layer", "1")])
        _status, index = self.request("/api/v1")
        self.assertIn("GET /api/v1/runtime/levels", index["endpoints"])

    def test_runtime_levels_validates_its_query(self) -> None:
        for query in (
            "", "?run_id=1", "?layer_id=bars", "?run_id=&layer_id=bars",
            "?run_id=1&layer_id=", "?run_id=1&layer_id=a&layer_id=b",
            "?run_id=1&layer_id=bars&extra=1", f"?run_id=1&layer_id={'x' * 300}",
        ):
            with self.subTest(query=query):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.request(f"/api/v1/runtime/levels{query}", token="secret-token")
                self.assertEqual(caught.exception.code, 400)
                caught.exception.close()
        self.assertEqual(self.supervisor.levels_requests, [])

    def test_runtime_levels_maps_runtime_errors(self) -> None:
        cases = (
            (RuntimeNotReady("visualization runtime control is not ready"), 503, "not_ready"),
            (RuntimeRunMismatch("runtime request targets run 1, active run is 2"), 409, "stale_run"),
            (RuntimeRemoteError("invalid_value", "no running layer 'x'", path="layer_id"), 400, "invalid_value"),
        )
        for error, code, name in cases:
            with self.subTest(code=name):
                self.supervisor.levels_error = error
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.request("/api/v1/runtime/levels?run_id=1&layer_id=x", token="secret-token")
                self.assertEqual(caught.exception.code, code)
                body = json.load(caught.exception)
                caught.exception.close()
                self.assertEqual(body["code"], name)
        self.assertEqual(body["path"], "layer_id")

    # ADR-0016: the color map's points are read and steered on their own route.

    def test_runtime_colors_requires_control_authentication(self) -> None:
        for method, payload in (("GET", None), ("POST", {"run_id": 1, "command": {"do": "home"}})):
            with self.subTest(method=method), self.assertRaises(urllib.error.HTTPError) as caught:
                self.request("/api/v1/runtime/colors", payload=payload, method=method)
            self.assertEqual(caught.exception.code, 401)
            caught.exception.close()
        self.assertEqual(self.supervisor.colors_requests, [])

    def test_runtime_colors_reads_and_relays_one_command(self) -> None:
        status, body = self.request("/api/v1/runtime/colors", token="secret-token")
        self.assertEqual((status, body), (200, {"source": "map", "look": {}}))
        command = {"do": "nudge", "point": "both", "kind": "warmer", "seconds": 3, "way": "dip"}
        status, _ = self.request("/api/v1/runtime/colors", payload={"run_id": 1, "command": command},
                                 token="secret-token", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(self.supervisor.colors_requests, [(None, None), (command, 1)])

    def test_runtime_colors_refuses_other_bodies_and_maps_errors(self) -> None:
        def refused(payload):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.request("/api/v1/runtime/colors", payload=payload, token="secret-token", method="POST")
            body = json.load(caught.exception)
            caught.exception.close()
            return caught.exception.code, body
        good = {"run_id": 1, "command": {"do": "home"}}
        for payload in ({}, {"run_id": 1}, {**good, "more": 1}, {**good, "run_id": None}, {**good, "command": "split"}):
            with self.subTest(payload=payload):
                self.assertEqual(refused(payload)[0], 400)
        self.assertEqual(self.supervisor.colors_requests, [])
        for error, code in (
            (RuntimeNotReady("not ready"), 503), (RuntimeRunMismatch("another run"), 409),
            (RuntimeRemoteError("invalid_value", "do must be one of", path="command.do"), 400),
        ):
            self.supervisor.levels_error = error
            status, body = refused(good)
            self.assertEqual(status, code)
        self.assertEqual(body["path"], "command.do")

    def test_runtime_patch_route_is_gone(self) -> None:
        # D-051: the standard library's unsupported-method reply, and no listing.
        payload = {"run_id": 1, "changes": [{"path": "visualizer.gradient", "value": True}]}
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/v1/runtime", payload=payload, token="secret-token", method="PATCH")
        self.assertEqual(caught.exception.code, 501)
        caught.exception.close()
        self.assertEqual(self.supervisor.runtime_commands, [])
        _status, index = self.request("/api/v1")
        # Only saved items change in part: a preset's category, and the library's.
        self.assertEqual(
            [entry for entry in index["endpoints"] if entry.startswith("PATCH")],
            ["PATCH /api/v1/presets/{preset_id}", "PATCH /api/v1/library/{kind}/{id}"],
        )
        self.assertIn("GET /api/v1/fft-library", index["endpoints"])

    def test_runtime_action_forwards_allowlisted_envelope(self) -> None:
        payload = {
            "run_id": 1,
            "expected_revision": 4,
            "action": "dynamic.reseed",
            "target": "active",
            "args": {},
        }
        status, body = self.request(
            "/api/v1/runtime/actions",
            payload=payload,
            token="secret-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["revision"], 5)
        self.assertEqual(self.supervisor.runtime_commands[-1]["operation"], "action")
        self.assertEqual(self.supervisor.runtime_commands[-1]["action"], "dynamic.reseed")

    def _structure_payload(self) -> dict:
        settings = {
            "theme": "ocean", "gradient": False, "overflow": True,
            "bars": True, "full": False,
            "shadow_enabled": False, "peak_enabled": False,
            "peak_color_mode": "contrast", "peak_fall_speed": 0.08,
            "peak_hold_frames": 8, "gain": 1.5,
            "smoothing_rise": 0.4, "smoothing_fall": 0.1,
            "dynamic_cycle_speed": 0.06, "dynamic_frozen": False,
        }
        return {
            "run_id": 1,
            "expected_revision": 4,
            "action": "structure.set",
            "args": self._structure_document(settings),
        }

    @staticmethod
    def _structure_document(settings: dict | None = None) -> dict:
        settings = settings or {"theme": "ocean", "peak_hold_frames": 8}
        return {
            "output_backend": "direct",
            "layers": [
                {
                    "layer_id": layer_id, "layer_type": "current-bars",
                    "analyzer_id": "main-audio", "visible": True,
                    "settings": settings,
                }
                for layer_id in ("top", "current-bars")
            ],
        }

    @staticmethod
    def _largest_structure_document() -> dict:
        """16 layers with 64-character IDs, every setting, and 16 weight and floor points.

        The keys come from the generated FFT catalog's default layer, so the
        fixture follows the real settings; values are lengthened to their longest
        plausible JSON (the web service doesn't validate layer keys).
        """
        catalog = json.loads(FFT_CATALOG_PATH.read_text(encoding="utf-8"))
        defaults = catalog["structure"]["layers"][0]["settings"]
        longest_text = {
            "theme": "dynamic_lateral_gradient",
            "particle_theme": "dynamic_lateral_gradient",
            "peak_color_mode": "contrast",
            "aggregation": "band_energy",
            "frequency_scale": "linear",
        }
        settings = {}
        for name, value in defaults.items():
            if isinstance(value, bool):
                settings[name] = value
            elif isinstance(value, int):
                settings[name] = value + 10
            elif isinstance(value, float):
                settings[name] = value + 0.0123456789012345
            elif isinstance(value, str):
                settings[name] = longest_text.get(name, value)
            else:
                settings[name] = value
        settings["rotation_change"] = "time_or_song"
        settings["rotation_themes"] = [f"my_{index}".ljust(32, "x") for index in range(8)]
        settings["weight_points"] = [
            {"position": index / 15 + 1e-13, "weight": 99.12345678901234}
            for index in range(15)
        ] + [{"position": 1.0, "weight": 0.123456789012345}]
        settings["floor_points"] = [
            {"position": index / 15 + 1e-13, "offset_db": -29.12345678901234}
            for index in range(15)
        ] + [{"position": 1.0, "offset_db": 29.123456789012345}]
        return {
            "output_backend": "pillow-bulk",
            "layers": [
                {
                    "layer_id": f"{index}".ljust(64, "x"), "layer_type": "current-bars",
                    "analyzer_id": "main-audio", "visible": True,
                    "settings": dict(settings),
                }
                for index in range(16)
            ],
            "colors": {
                **catalog["structure"]["colors"], "theme": "dynamic_lateral_gradient",
                "rotation_change": "time_or_song", "rotation_themes": settings["rotation_themes"],
                "rotation_seconds": 60.0123456789012345, "rotation_fade_seconds": 2.0123456789012345,
            },
        }

    def test_largest_weighted_structure_fits_the_web_and_launch_bounds(self) -> None:
        # web-control-refactor M2 AC 8: weight_points[k].weight sits at depth 6
        # of _bounded_runtime_value's 8, and 16 points stay under the 64-item cap.
        # fft-level-controls M4: a layer's settings (54 keys with
        # the particle and analysis settings) stay under the 64-field cap on every object.
        document = self._largest_structure_document()
        settings = document["layers"][0]["settings"]
        self.assertEqual(len(settings), 54)
        self.assertLessEqual(len(settings), MAX_RUNTIME_CHANGES)
        encoded = json.dumps(document, separators=(",", ":"), allow_nan=False)
        self.assertLessEqual(len(encoded.encode("utf-8")), MAX_LAUNCH_STRUCTURE_BYTES)

        status, _body = self.request(
            "/api/v1/run",
            payload={"visualization_id": "fft", "parameters": {}, "structure": document},
            token="secret-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.supervisor.start_kwargs[-1], {"structure": document})

        status, _body = self.request(
            "/api/v1/runtime/actions",
            payload={
                "run_id": 1, "expected_revision": 4,
                "action": "structure.set", "args": document,
            },
            token="secret-token",
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.supervisor.runtime_commands[-1]["args"], document)

    def test_a_snapshot_of_the_largest_structure_crosses_the_control_socket(self) -> None:
        """Its settings' descriptions go with it, which 64 KiB had no room for."""
        from matrix_controller.runtime_transport import _json_frame, _read_frame

        structure = json.loads(FFT_CATALOG_PATH.read_text(encoding="utf-8"))["structure"]
        message = {"structure": {**structure, **self._largest_structure_document()}}
        frame = _json_frame(message)
        self.assertGreater(len(frame), 64 * 1024)
        near, far = socket.socketpair()
        with near, far:
            sender = threading.Thread(target=near.sendall, args=(frame,))
            sender.start()
            self.assertEqual(_read_frame(far, 5.0), message)
            sender.join(timeout=5)

    def test_runtime_structure_batch_passes_existing_action_bounds(self) -> None:
        status, _body = self.request(
            "/api/v1/runtime/actions",
            payload=self._structure_payload(),
            token="secret-token",
        )
        self.assertEqual(status, 200)
        command = self.supervisor.runtime_commands[-1]
        self.assertEqual(command["action"], "structure.set")
        self.assertEqual(
            command["args"]["layers"][0]["settings"]["peak_hold_frames"],
            8,
        )

    def test_runtime_structure_errors_include_bounded_field_path(self) -> None:
        from matrix_controller.runtime_transport import RuntimeRemoteError

        for error, status in (
            (RuntimeRemoteError(
                "invalid_reference",
                "unknown layer ID",
                path="structure.layers[1].settings.max_freq",
            ), 400),
            (RuntimeRemoteError("revision_conflict", "runtime state changed"), 409),
            (RuntimeRemoteError("busy", "structural request in flight"), 503),
        ):
            self.supervisor.runtime_error = error
            with self.subTest(code=error.code), self.assertRaises(
                urllib.error.HTTPError
            ) as caught:
                self.request(
                    "/api/v1/runtime/actions",
                    payload=self._structure_payload(),
                    token="secret-token",
                )
            body = json.loads(caught.exception.read().decode("utf-8"))
            caught.exception.close()
            self.assertEqual(caught.exception.code, status)
            self.assertEqual(body["code"], error.code)
            if error.path is None:
                self.assertNotIn("path", body)
            else:
                self.assertEqual(body["path"], error.path)

    def test_stop_requires_token_and_quits_current_visualization(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/v1/stop", payload={})
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()

        status, body = self.request("/api/v1/stop", payload={}, token="secret-token")
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "idle")
        self.assertEqual(self.supervisor.stop_count, 1)

    def test_status_carries_a_null_frame_rate_without_a_sampler(self) -> None:
        status, body = self.request("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"state": "idle", "visualization_id": None, "frame_rate": None})

    def test_status_and_stop_carry_the_sampler_frame_rate(self) -> None:
        # fft-live-fps D-011: the field comes from the sampler, per request.
        class Sampler:
            def __init__(self) -> None:
                self.seen: list[dict] = []

            def frame_rate(self, status):
                self.seen.append(dict(status))
                return {"state": "live", "swap_fps": 59.5, "age_seconds": len(self.seen)}

        sampler = Sampler()
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                pairing_manager=self.pairing,
                frame_rate=sampler,
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url, self.base_url = self.base_url, "http://%s:%d" % server.server_address
        try:
            _, first = self.request("/api/v1/status")
            _, second = self.request("/api/v1/status")
            _, stopped = self.request("/api/v1/stop", payload={}, token="secret-token")
        finally:
            self.base_url = base_url
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(first["state"], "idle")
        self.assertEqual(first["frame_rate"]["swap_fps"], 59.5)
        self.assertEqual(
            [first["frame_rate"]["age_seconds"], second["frame_rate"]["age_seconds"]], [1, 2]
        )
        self.assertEqual(stopped["frame_rate"]["age_seconds"], 3)
        self.assertEqual(sampler.seen[0], {"state": "idle", "visualization_id": None})

    def test_boot_pairing_code_creates_control_only_session(self) -> None:
        status, paired = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
        )
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(paired["token"]), 22)

        status, body = self.request(
            "/api/v1/stop",
            payload={},
            token=paired["token"],
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "idle")

        with self.assertRaises(urllib.error.HTTPError) as blocked:
            self.request(
                "/api/v1/network/provision",
                payload={
                    "ssid": "Home",
                    "passphrase": "password",
                    "hidden": False,
                    "confirm_disconnect": True,
                },
                token=paired["token"],
            )
        self.assertEqual(blocked.exception.code, 403)
        blocked.exception.close()

    def test_pairing_code_is_reusable_and_temporary_session_can_logout(self) -> None:
        _, first = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
        )
        _, second = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
        )
        self.assertTrue(first["token"])
        self.assertTrue(second["token"])

        status, pairing_status = self.request(
            "/api/v1/pairing/status",
            token=first["token"],
        )
        self.assertEqual(status, 200)
        self.assertTrue(pairing_status["authorized"])
        self.assertTrue(pairing_status["temporary_session"])

        status, _body = self.request(
            "/api/v1/pairing/logout",
            payload={},
            token=first["token"],
        )
        self.assertEqual(status, 200)
        with self.assertRaises(urllib.error.HTTPError) as logged_out:
            self.request("/api/v1/stop", payload={}, token=first["token"])
        self.assertEqual(logged_out.exception.code, 401)
        logged_out.exception.close()

    def test_browser_pairing_cookie_survives_pages_and_requires_same_origin_for_mutation(self) -> None:
        status, paired, response_headers = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
            headers={"X-RGB-Matrix-Session": "cookie"},
            include_headers=True,
        )
        self.assertEqual(status, 200)
        self.assertTrue(paired["paired"])
        self.assertNotIn("token", paired)

        set_cookie = response_headers["Set-Cookie"]
        self.assertIn("rgb_matrix_session=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Strict", set_cookie)
        self.assertIn("Path=/", set_cookie)
        self.assertIn("Max-Age=14400", set_cookie)
        self.assertNotIn("Secure", set_cookie)
        cookie = set_cookie.split(";", 1)[0]

        status, pairing_status = self.request(
            "/api/v1/pairing/status",
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200)
        self.assertTrue(pairing_status["authorized"])
        self.assertTrue(pairing_status["temporary_session"])

        # Reading state is safe without an Origin header. Mutations using ambient
        # cookie authority must prove that the browser is on this exact origin.
        status, runtime = self.request(
            "/api/v1/runtime",
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200)
        self.assertEqual(runtime["visualization_id"], "fft")

        with self.assertRaises(urllib.error.HTTPError) as missing_origin:
            self.request("/api/v1/stop", payload={}, headers={"Cookie": cookie})
        self.assertEqual(missing_origin.exception.code, 403)
        missing_origin.exception.close()

        with self.assertRaises(urllib.error.HTTPError) as wrong_origin:
            self.request(
                "/api/v1/stop",
                payload={},
                headers={"Cookie": cookie, "Origin": "http://example.invalid"},
            )
        self.assertEqual(wrong_origin.exception.code, 403)
        wrong_origin.exception.close()

        status, runtime = self.request(
            "/api/v1/runtime/actions",
            payload={
                "run_id": 1,
                "expected_revision": 4,
                "action": "dynamic.reseed",
                "args": {},
            },
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertEqual(status, 200)
        self.assertEqual(runtime["revision"], 5)

        status, _body = self.request(
            "/api/v1/stop",
            payload={},
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertEqual(status, 200)

        with self.assertRaises(urllib.error.HTTPError) as blocked_network:
            self.request(
                "/api/v1/network/provision",
                payload={
                    "ssid": "Home",
                    "passphrase": "password",
                    "hidden": False,
                    "confirm_disconnect": True,
                },
                headers={"Cookie": cookie, "Origin": self.base_url},
            )
        self.assertEqual(blocked_network.exception.code, 403)
        blocked_network.exception.close()

        status, _body, logout_headers = self.request(
            "/api/v1/pairing/logout",
            payload={},
            headers={"Cookie": cookie, "Origin": self.base_url},
            include_headers=True,
        )
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", logout_headers["Set-Cookie"])
        with self.assertRaises(urllib.error.HTTPError) as logged_out:
            self.request("/api/v1/runtime", headers={"Cookie": cookie})
        self.assertEqual(logged_out.exception.code, 401)
        logged_out.exception.close()

    def test_non_object_json_is_rejected(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/v1/run", payload=["fft"], token="secret-token")
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_network_status_is_proxied_without_token(self) -> None:
        status, body = self.request("/api/v1/network/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["mode"], "lan")
        self.assertEqual(self.network.requests[-1], ("status", None, None))

    def test_network_provision_forwards_body_and_bearer_token(self) -> None:
        payload = {
            "ssid": "Home",
            "passphrase": "password",
            "hidden": False,
            "confirm_disconnect": True,
        }
        status, body = self.request(
            "/api/v1/network/provision", payload=payload, token="setup-token"
        )
        self.assertEqual(status, 202)
        self.assertEqual(body["job_id"], "job-1")
        self.assertEqual(self.network.requests[-1], ("provision", payload, "setup-token"))

    def test_preset_routes_without_a_store_are_unavailable(self) -> None:
        for method, path in (("GET", "/api/v1/presets"), ("POST", "/api/v1/presets")):
            with self.subTest(method=method), self.assertRaises(urllib.error.HTTPError) as caught:
                self.request(
                    path,
                    payload={} if method == "POST" else None,
                    method=method,
                    token="secret-token",
                )
            self.assertEqual(caught.exception.code, 503)
            self.assertEqual(json.load(caught.exception)["code"], "preset_store_unavailable")
            caught.exception.close()

    def test_endpoint_list_names_the_preset_and_bluetooth_routes(self) -> None:
        _, body = self.request("/api/v1")
        for endpoint in (
            "GET /api/v1/presets",
            "GET /api/v1/presets/{preset_id}",
            "POST /api/v1/presets",
            "PUT /api/v1/presets/{preset_id}",
            "DELETE /api/v1/presets/{preset_id}",
            "GET /api/v1/bluetooth",
            "POST /api/v1/bluetooth/actions",
            "GET /api/v1/audio/sources",
        ):
            self.assertIn(endpoint, body["endpoints"])

    def test_runtime_routes_are_unchanged_by_cellular_automata(self) -> None:
        # cellular-automata M3 A1: live controls reuse FFT's three runtime routes.
        _, body = self.request("/api/v1")
        self.assertEqual(
            [entry for entry in body["endpoints"] if "/api/v1/runtime" in entry],
            [
                "GET /api/v1/runtime",
                "GET /api/v1/runtime/levels",
                "GET /api/v1/runtime/noise",
                "GET /api/v1/runtime/colors",
                "POST /api/v1/runtime/actions",
                "POST /api/v1/runtime/colors",
            ],
        )

    def test_bluetooth_without_a_controller_is_unavailable(self) -> None:
        status, body = self.request("/api/v1/bluetooth", token="secret-token")
        self.assertEqual(status, 200)
        self.assertEqual(body["available"], False)
        self.assertEqual(body["reason"], "Bluetooth control is not configured")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(
                "/api/v1/bluetooth/actions",
                payload={"action": "window.open"},
                token="secret-token",
            )
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(json.load(caught.exception)["code"], "bluetooth_unavailable")
        caught.exception.close()
        status, body = self.request("/api/v1/audio/sources", token="secret-token")
        self.assertEqual(status, 200)
        self.assertEqual(body["sources"][1]["connected"], None)


class PresetApiTests(unittest.TestCase):
    """M3 criteria 2-4 and 9 over HTTP, with a real store in a temp directory."""

    request = WebServiceTests.request
    _structure_document = staticmethod(WebServiceTests._structure_document)

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.preset_path = Path(self.directory.name) / "fft-presets.json"
        self.fft = build_default_registry().get("fft")
        self.store = PresetStore(
            self.preset_path,
            validate_structure=validate_launch_structure,
        )
        self.program_files_directory = Path(self.directory.name) / "program-files"
        self.files = ProgramFileStore(build_default_registry(), self.program_files_directory)
        self.supervisor = FakeSupervisor()
        self.pairing = PairingManager(
            "012345",
            token_factory=lambda: "temporary-session-token-with-128-bits",
        )
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=self.pairing,
                preset_store=self.store,
                program_files=self.files,
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"
        _, paired = self.request("/api/v1/pairing/exchange", payload={"code": "012345"})
        self.session = paired["token"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.directory.cleanup()

    def error(self, path: str, **kwargs) -> tuple[int, dict]:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(path, **kwargs)
        try:
            return caught.exception.code, json.load(caught.exception)
        finally:
            caught.exception.close()

    def preset_payload(self, name: str = "Warm bass") -> dict:
        return {"name": name, "structure": self._structure_document()}

    def test_paired_session_saves_loads_launches_edits_and_deletes(self) -> None:
        status, created = self.request(
            "/api/v1/presets", payload=self.preset_payload(), token=self.session
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["revision"], 1)
        preset_id = created["preset_id"]

        status, listing = self.request("/api/v1/presets", token=self.session)
        self.assertEqual(status, 200)
        self.assertEqual(
            listing["presets"],
            [
                {
                    "preset_id": preset_id,
                    "name": "Warm bass",
                    "description": "",
                    "kind": "preset",
                    "category": "uncategorized",
                    "revision": 1,
                }
            ],
        )
        self.assertEqual(listing["limits"]["max_presets"], MAX_PRESETS)

        status, loaded = self.request(f"/api/v1/presets/{preset_id}", token=self.session)
        self.assertEqual(status, 200)
        # fft-analysis-window D-004: a preset carries no launch parameters.
        self.assertNotIn("parameters", loaded)
        self.assertNotIn("parameters", created)

        # The loaded structure goes to launch unchanged, beside the page's own
        # analyzer settings.
        status, _ = self.request(
            "/api/v1/run",
            payload={
                "visualization_id": "fft",
                "parameters": {"audio_source": "bluetooth"},
                "structure": loaded["structure"],
            },
            token=self.session,
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.supervisor.started[-1], ("fft", {"audio_source": "bluetooth"}))
        self.assertEqual(self.supervisor.start_kwargs[-1], {"structure": loaded["structure"]})

        # D-071: an optional description, returned by get and list.
        replacement = dict(
            self.preset_payload("Renamed"), expected_revision=1, description="For the kick"
        )
        status, replaced = self.request(
            f"/api/v1/presets/{preset_id}",
            payload=replacement,
            method="PUT",
            token=self.session,
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            (replaced["name"], replaced["description"], replaced["revision"]),
            ("Renamed", "For the kick", 2),
        )
        status, listing = self.request("/api/v1/presets", token=self.session)
        self.assertEqual(listing["presets"][0]["description"], "For the kick")

        before = self.preset_path.read_bytes()
        for method, payload in (
            ("PUT", replacement),
            ("DELETE", {"expected_revision": 1}),
        ):
            with self.subTest(method=method):
                status, body = self.error(
                    f"/api/v1/presets/{preset_id}",
                    payload=payload,
                    method=method,
                    token=self.session,
                )
                self.assertEqual(status, 409)
                self.assertEqual(body["code"], "revision_conflict")
                self.assertEqual(body["current_revision"], 2)
        self.assertEqual(self.preset_path.read_bytes(), before)

        status, deleted = self.request(
            f"/api/v1/presets/{preset_id}",
            payload={"expected_revision": 2},
            method="DELETE",
            token=self.session,
        )
        self.assertEqual((status, deleted), (200, {"deleted": True, "preset_id": preset_id}))
        status, body = self.error(f"/api/v1/presets/{preset_id}", token=self.session)
        self.assertEqual((status, body["code"]), (404, "preset_not_found"))

    def test_rejections_carry_codes_and_leave_the_file_unchanged(self) -> None:
        self.request("/api/v1/presets", payload=self.preset_payload(), token=self.session)
        before = self.preset_path.read_bytes()
        oversize = self._structure_document()
        oversize["layers"][0]["settings"]["pad"] = ["x" * 250 for _ in range(32)]
        # About 40 KB: over the 32 KB structure cap, under the 64 KB request cap.
        oversize["layers"] = [oversize["layers"][0]] * 9
        self.assertGreater(len(json.dumps(oversize)), MAX_LAUNCH_STRUCTURE_BYTES)
        cases = {
            "duplicate name": (dict(self.preset_payload("WARM BASS")), 409, "name_conflict"),
            "empty name": (dict(self.preset_payload(" ")), 400, "invalid_preset"),
            # fft-analysis-window D-004: any parameters field is refused.
            "parameters": (
                dict(self.preset_payload("x"), parameters={"audio_source": "usb-mic"}),
                400,
                "invalid_preset",
            ),
            "empty parameters": (
                dict(self.preset_payload("x"), parameters={}),
                400,
                "invalid_preset",
            ),
            "structure list": (dict(self.preset_payload("x"), structure=[]), 400, "invalid_preset"),
            "structure over 32 KB": (
                dict(self.preset_payload("x"), structure=oversize),
                400,
                "invalid_preset",
            ),
        }
        for label, (payload, expected_status, code) in cases.items():
            with self.subTest(label):
                status, body = self.error("/api/v1/presets", payload=payload, token=self.session)
                self.assertEqual((status, body["code"]), (expected_status, code))
        for method, path in (
            ("GET", "/api/v1/presets/0000000000000000"),
            ("PUT", "/api/v1/presets/0000000000000000"),
            ("DELETE", "/api/v1/presets/0000000000000000"),
        ):
            with self.subTest(method=method):
                payload = None
                if method == "PUT":
                    payload = dict(self.preset_payload("y"), expected_revision=1)
                elif method == "DELETE":
                    payload = {"expected_revision": 1}
                status, body = self.error(path, payload=payload, method=method, token=self.session)
                self.assertEqual((status, body["code"]), (404, "preset_not_found"))
        status, _ = self.error("/api/v1/presets/a/b", token=self.session)
        self.assertEqual(status, 404)
        self.assertEqual(self.preset_path.read_bytes(), before)

    def test_the_33rd_preset_returns_limit_exceeded(self) -> None:
        for index in range(MAX_PRESETS):
            self.store.create({"name": f"Preset {index}", "structure": {}})
        before = self.preset_path.read_bytes()
        status, body = self.error(
            "/api/v1/presets", payload=self.preset_payload("Extra"), token=self.session
        )
        self.assertEqual((status, body["code"]), (400, "limit_exceeded"))
        self.assertEqual(self.preset_path.read_bytes(), before)

    def test_a_corrupt_file_makes_every_route_unavailable(self) -> None:
        self.preset_path.write_bytes(b'{"version": 9, "presets": []}')
        for method, path, payload in (
            ("GET", "/api/v1/presets", None),
            ("GET", "/api/v1/presets/0000000000000000", None),
            ("POST", "/api/v1/presets", self.preset_payload()),
            ("PUT", "/api/v1/presets/0000000000000000", dict(self.preset_payload(), expected_revision=1)),
            ("DELETE", "/api/v1/presets/0000000000000000", {"expected_revision": 1}),
            ("PATCH", "/api/v1/presets/0000000000000000", {"expected_revision": 1, "category": "x"}),
        ):
            with self.subTest(method=method, path=path):
                status, body = self.error(path, payload=payload, method=method, token=self.session)
                self.assertEqual((status, body["code"]), (503, "preset_store_unavailable"))
        # D-031: the library still answers, reporting the preset section only,
        # including for a file too deeply nested to decode.
        for raw in (b'{"version": 9, "presets": []}', b"[" * 100_000 + b"]" * 100_000):
            with self.subTest(raw=raw[:20]):
                self.preset_path.write_bytes(raw)
                status, library = self.request("/api/v1/fft-library", token=self.session)
                self.assertEqual(status, 200)
                self.assertEqual(library["presets"]["code"], "preset_store_unavailable")
                self.assertNotIn("presets", library["presets"])
                self.assertIsNone(library["themes"]["error"])
                self.assertEqual(self.preset_path.read_bytes(), raw)

    def test_authorization_and_cookie_origin(self) -> None:
        for method, path, payload in (
            ("GET", "/api/v1/presets", None),
            ("GET", "/api/v1/presets/0000000000000000", None),
            ("POST", "/api/v1/presets", self.preset_payload()),
            ("PUT", "/api/v1/presets/0000000000000000", {}),
            ("DELETE", "/api/v1/presets/0000000000000000", {}),
            ("PATCH", "/api/v1/presets/0000000000000000", {}),
            ("GET", "/api/v1/fft-library", None),
        ):
            with self.subTest(method=method, path=path):
                status, _ = self.error(path, payload=payload, method=method)
                self.assertEqual(status, 401)
                status, _ = self.error(path, payload=payload, method=method, token="wrong")
                self.assertEqual(status, 401)
        self.assertFalse(self.preset_path.exists())

        # The admin bearer token also passes control authorization.
        status, created = self.request(
            "/api/v1/presets", payload=self.preset_payload(), token="secret-token"
        )
        self.assertEqual(status, 201)

        _, _, headers = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
            headers={"X-RGB-Matrix-Session": "cookie"},
            include_headers=True,
        )
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        path = f"/api/v1/presets/{created['preset_id']}"
        status, _ = self.request(path, headers={"Cookie": cookie})
        self.assertEqual(status, 200)  # reads need no Origin

        status, _ = self.request("/api/v1/fft-library", headers={"Cookie": cookie})
        self.assertEqual(status, 200)  # the library read needs no Origin either

        replacement = dict(self.preset_payload("Cookie edit"), expected_revision=1)
        for method, payload in (
            ("POST", self.preset_payload("Other")),
            ("PUT", replacement),
            ("DELETE", {"expected_revision": 1}),
            ("PATCH", {"expected_revision": 1, "category": "x"}),
        ):
            target = "/api/v1/presets" if method == "POST" else path
            for origin in (None, "http://example.invalid"):
                with self.subTest(method=method, origin=origin):
                    extra = {"Cookie": cookie}
                    if origin:
                        extra["Origin"] = origin
                    status, _ = self.error(target, payload=payload, method=method, headers=extra)
                    self.assertEqual(status, 403)
        status, edited = self.request(
            path,
            payload=replacement,
            method="PUT",
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertEqual((status, edited["revision"]), (200, 2))
        status, moved = self.request(
            path,
            payload={"expected_revision": 2, "category": "Cookie"},
            method="PATCH",
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertEqual((status, moved["revision"], moved["category"]), (200, 3, "Cookie"))
        status, _ = self.request(
            path,
            payload={"expected_revision": 3},
            method="DELETE",
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertEqual(status, 200)

        # Pairing still doesn't grant network administration.
        status, _ = self.error(
            "/api/v1/network/forget", payload={"profile": "x"}, token=self.session
        )
        self.assertEqual(status, 403)

    # fft-authoring-workflow M6 (D-029, D-031).

    def layer_payload(self, name: str) -> dict:
        structure = self._structure_document()
        structure["layers"] = structure["layers"][:1]
        return {"name": name, "structure": structure, "kind": "layer"}

    def test_kinds_and_categories_over_http(self) -> None:
        status, layer = self.request(
            "/api/v1/presets",
            payload=dict(self.layer_payload("Bass layer"), category=" Bass "),
            token=self.session,
        )
        self.assertEqual((status, layer["kind"], layer["category"]), (201, "layer", "Bass"))
        path = f"/api/v1/presets/{layer['preset_id']}"
        status, body = self.error(
            path,
            payload=dict(self.layer_payload("Bass layer"), expected_revision=1, kind="preset"),
            method="PUT",
            token=self.session,
        )
        self.assertEqual((status, body["code"]), (400, "invalid_preset"))

        status, moved = self.request(
            path,
            payload={"expected_revision": 1, "category": "Kick"},
            method="PATCH",
            token=self.session,
        )
        self.assertEqual(status, 200)
        self.assertEqual(moved, dict(layer, category="Kick", revision=2))
        self.assertNotIn("parameters", moved)
        status, body = self.error(
            path,
            payload={"expected_revision": 1, "category": "x"},
            method="PATCH",
            token=self.session,
        )
        self.assertEqual((status, body["code"], body["current_revision"]), (409, "revision_conflict", 2))
        status, body = self.error(
            "/api/v1/presets/ffffffffffffffff",
            payload={"expected_revision": 1, "category": "x"},
            method="PATCH",
            token=self.session,
        )
        self.assertEqual((status, body["code"]), (404, "preset_not_found"))
        status, body = self.error(
            path, payload={"expected_revision": 2, "name": "x"}, method="PATCH", token=self.session
        )
        self.assertEqual((status, body["code"]), (400, "invalid_preset"))
        # PATCH anywhere else keeps the unsupported-method reply (D-051).
        for other in ("/api/v1/presets", "/api/v1/fft-library", "/api/v1/runtime"):
            with self.subTest(other):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.request(other, payload={}, method="PATCH", token=self.session)
                self.assertEqual(caught.exception.code, 501)
                caught.exception.close()
        self.assertEqual(self.store.get(layer["preset_id"]), moved)

    def test_library_returns_full_records_and_the_custom_theme_file(self) -> None:
        _, full = self.request(
            "/api/v1/presets",
            payload=dict(self.preset_payload("Full"), description="Two words", category="Live"),
            token=self.session,
        )
        _, layer = self.request(
            "/api/v1/presets",
            payload=self.layer_payload("Layer"),
            token=self.session,
        )
        before = self.preset_path.read_bytes()
        status, library = self.request("/api/v1/fft-library", token=self.session)
        self.assertEqual(status, 200)
        self.assertEqual(set(library), {"presets", "themes"})
        self.assertEqual(library["presets"]["presets"], [full, layer])
        self.assertEqual(library["presets"]["limits"], self.store.limits())
        self.assertEqual(library["themes"], self.files.snapshot("fft", "themes"))
        self.assertEqual(library["themes"]["source"], "default")
        self.assertEqual(library["themes"]["revision"], 0)
        self.assertEqual(self.preset_path.read_bytes(), before)
        self.assertFalse(self.program_files_directory.exists())

        # A saved custom-theme file comes back with its revision.
        document = library["themes"]["document"]
        status, saved = self.request(
            "/api/v1/programs/fft/files/themes",
            payload={"expected_revision": 0, "document": document},
            method="PUT",
            token=self.session,
        )
        self.assertEqual(status, 200)
        _, library = self.request("/api/v1/fft-library", token=self.session)
        self.assertEqual((library["themes"]["revision"], library["themes"]["source"]), (1, "stored"))

        # An unusable custom-theme file is reported in its own section; the presets
        # still come back, and nothing is rewritten.
        theme_file = self.program_files_directory / "fft.themes.json"
        theme_file.write_bytes(b"{not json")
        status, library = self.request("/api/v1/fft-library", token=self.session)
        self.assertEqual(status, 200)
        self.assertIsNone(library["themes"]["revision"])
        self.assertIn("not valid JSON", library["themes"]["error"])
        self.assertEqual(library["presets"]["presets"], [full, layer])
        self.assertEqual(theme_file.read_bytes(), b"{not json")
        self.assertEqual(self.preset_path.read_bytes(), before)

    def test_library_reports_unconfigured_stores(self) -> None:
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=self.pairing,
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"http://{host}:{port}/api/v1/fft-library",
                    headers={"Authorization": "Bearer secret-token"},
                ),
                timeout=2,
            ) as response:
                library = json.load(response)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(
                    urllib.request.Request(
                        f"http://{host}:{port}/api/v1/presets/0000000000000000",
                        data=json.dumps({"expected_revision": 1, "category": "x"}).encode(),
                        method="PATCH",
                        headers={
                            "Authorization": "Bearer secret-token",
                            "Content-Type": "application/json",
                        },
                    ),
                    timeout=2,
                )
            try:
                self.assertEqual(caught.exception.code, 503)
                self.assertEqual(json.load(caught.exception)["code"], "preset_store_unavailable")
            finally:
                caught.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(library["presets"]["code"], "preset_store_unavailable")
        # The page shows it (quick-items D-001, D-002).
        self.assertEqual(library["presets"]["error"], "the scene and layer store is unavailable")
        self.assertEqual(library["themes"]["code"], "program_file_unavailable")


class BluetoothApiTests(unittest.TestCase):
    """M3 criteria 5-9 over HTTP, with the fake backend."""

    request = WebServiceTests.request
    error = PresetApiTests.error

    def setUp(self) -> None:
        self.backend = FakeBluetoothBackend(
            [
                BluetoothDevice(
                    "AA:BB:CC:DD:EE:01", "Pixel", paired=True, trusted=False, connected=False
                )
            ]
        )
        self.bluetooth = BluetoothController(self.backend, timer_factory=None)
        self.supervisor = FakeSupervisor()
        self.pairing = PairingManager(
            "012345",
            token_factory=lambda: "temporary-session-token-with-128-bits",
        )
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=self.pairing,
                bluetooth=self.bluetooth,
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"
        _, paired = self.request("/api/v1/pairing/exchange", payload={"code": "012345"})
        self.session = paired["token"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def act(self, **payload) -> dict:
        _, body = self.request("/api/v1/bluetooth/actions", payload=payload, token=self.session)
        return body

    def test_paired_session_pairs_trusts_and_forgets_a_phone(self) -> None:
        status, body = self.request("/api/v1/bluetooth", token=self.session)
        self.assertEqual((status, body["available"], body["window"]["open"]), (200, True, False))
        phone_id = body["devices"][0]["device_id"]

        body = self.act(action="window.open")
        self.assertTrue(body["window"]["open"])
        decision = self.backend.request_confirmation("AA:BB:CC:DD:EE:04", "New phone", 4321)
        _, body = self.request("/api/v1/bluetooth", token=self.session)
        pending = body["pending_request"]
        self.assertEqual((pending["code"], pending["name"]), ("004321", "New phone"))
        self.act(action="request.confirm", request_id=pending["request_id"])
        self.assertEqual(decision.outcome, "accepted")

        status, error = self.error(
            "/api/v1/bluetooth/actions",
            payload={"action": "request.confirm", "request_id": pending["request_id"]},
            token=self.session,
        )
        self.assertEqual((status, error["code"]), (409, "stale_request"))

        body = self.act(action="device.trust", device_id=phone_id)
        self.assertEqual(body["devices"][0]["trusted"], True)
        status, error = self.error(
            "/api/v1/bluetooth/actions",
            payload={"action": "device.forget", "device_id": phone_id, "confirm": False},
            token=self.session,
        )
        self.assertEqual((status, error["code"]), (400, "confirmation_required"))
        status, error = self.error(
            "/api/v1/bluetooth/actions",
            payload={"action": "device.connect", "device_id": "0" * 16},
            token=self.session,
        )
        self.assertEqual((status, error["code"]), (404, "device_not_found"))
        body = self.act(action="device.forget", device_id=phone_id, confirm=True)
        self.assertEqual(body["devices"], [])
        body = self.act(action="window.close")
        self.assertFalse(body["window"]["open"])
        self.assertNotIn("AA:BB", json.dumps(body))

    def test_unavailable_backend(self) -> None:
        self.backend.unavailable_reason = "BlueZ is not running"
        status, body = self.request("/api/v1/bluetooth", token=self.session)
        self.assertEqual((status, body["available"], body["reason"]), (200, False, "BlueZ is not running"))
        status, error = self.error(
            "/api/v1/bluetooth/actions", payload={"action": "window.open"}, token=self.session
        )
        self.assertEqual((status, error["code"]), (503, "bluetooth_unavailable"))
        # Other routes still work.
        status, _ = self.request("/api/v1/status")
        self.assertEqual(status, 200)

    def test_the_service_log_carries_no_address_code_name_or_id(self) -> None:
        # Criterion 6: the access log (journald) sees every request line.
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            self.act(action="window.open")
            self.backend.request_confirmation("AA:BB:CC:DD:EE:04", "New phone", 987123)
            _, body = self.request("/api/v1/bluetooth", token=self.session)
            request_id = body["pending_request"]["request_id"]
            phone_id = next(d["device_id"] for d in body["devices"] if d["name"] == "Pixel")
            self.act(action="request.confirm", request_id=request_id)
            self.act(action="device.trust", device_id=phone_id)
            self.error(
                "/api/v1/bluetooth/actions",
                payload={"action": "device.connect", "device_id": "0" * 16},
                token=self.session,
            )
            self.backend.fail_with = "Failed"
            self.error(
                "/api/v1/bluetooth/actions",
                payload={"action": "device.disconnect", "device_id": phone_id},
                token=self.session,
            )
            self.backend.fail_with = None
            self.act(action="window.close")
        text = log.getvalue()
        self.assertIn("POST /api/v1/bluetooth/actions", text)  # the log was captured
        for secret in (
            "AA:BB:CC:DD:EE",
            "aa:bb:cc:dd:ee",
            "AA_BB_CC_DD_EE",
            "987123",
            "New phone",
            "Pixel",
            phone_id,
            request_id,
        ):
            self.assertNotIn(secret, text)

    def test_unexpected_errors_return_a_fixed_body(self) -> None:
        def broken():
            raise KeyError("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01")

        self.backend.devices = broken
        for method, path, payload in (
            ("GET", "/api/v1/bluetooth", None),
            ("GET", "/api/v1/audio/sources", None),
            ("POST", "/api/v1/bluetooth/actions", {"action": "device.trust", "device_id": "0" * 16}),
        ):
            with self.subTest(path=path):
                status, body = self.error(path, payload=payload, method=method, token=self.session)
                self.assertEqual(
                    (status, body),
                    (500, {"error": "Bluetooth request failed", "code": "bluetooth_failed"}),
                )

    def test_source_catalog_reports_the_running_fft_source(self) -> None:
        status, body = self.request("/api/v1/audio/sources", token=self.session)
        self.assertEqual(status, 200)
        self.assertEqual(body["sources"][0], {"source_id": "usb-mic", "availability": "checked_at_launch"})
        self.assertEqual(body["sources"][1]["connected"], False)
        self.assertIsNone(body["active_source"])
        self.supervisor.status = lambda: {
            "state": "running",
            "visualization_id": "fft",
            "parameters": {"audio_source": "bluetooth"},
        }
        _, body = self.request("/api/v1/audio/sources", token=self.session)
        self.assertEqual(body["active_source"], "bluetooth")

    def test_authorization_and_cookie_origin(self) -> None:
        for method, path, payload in (
            ("GET", "/api/v1/bluetooth", None),
            ("GET", "/api/v1/audio/sources", None),
            ("POST", "/api/v1/bluetooth/actions", {"action": "window.open"}),
        ):
            with self.subTest(path=path):
                status, _ = self.error(path, payload=payload, method=method)
                self.assertEqual(status, 401)
        _, _, headers = self.request(
            "/api/v1/pairing/exchange",
            payload={"code": "012345"},
            headers={"X-RGB-Matrix-Session": "cookie"},
            include_headers=True,
        )
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        status, _ = self.request("/api/v1/bluetooth", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        status, _ = self.error(
            "/api/v1/bluetooth/actions",
            payload={"action": "window.open"},
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.backend.calls, [])
        _, body = self.request(
            "/api/v1/bluetooth/actions",
            payload={"action": "window.open"},
            headers={"Cookie": cookie, "Origin": self.base_url},
        )
        self.assertTrue(body["window"]["open"])
        status, _ = self.error(
            "/api/v1/network/forget", payload={"profile": "x"}, token=self.session
        )
        self.assertEqual(status, 403)



class _SleepingProcess:
    """A fake child that runs until the supervisor signals its group."""

    def __init__(self, pid: int):
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        return 0 if self.returncode is None else self.returncode


class _ProcessFactory:
    def __init__(self):
        self.calls: list[list[str]] = []
        self.environments: list[dict[str, str]] = []
        self.processes: list[_SleepingProcess] = []

    def __call__(self, argv, **kwargs):
        process = _SleepingProcess(2000 + len(self.processes))
        self.calls.append(list(argv))
        self.environments.append(kwargs.get("env") or {})
        self.processes.append(process)
        return process

    def signal(self, group_id: int, _signum: int) -> None:
        for process in self.processes:
            if process.pid == group_id:
                process.returncode = 0


class MatrixSettingsApiTests(unittest.TestCase):
    """M4 criterion 6 over HTTP, with pairing still required (the code default)."""

    request = WebServiceTests.request
    error = PresetApiTests.error

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "matrix-settings.json"
        self.config_values = config_matrix_values({"led_gpio_mapping": "adafruit-hat-pwm"})
        self.store = MatrixSettingsStore(self.path, config_values=self.config_values)
        self.server = self.serve(self.store)
        _, paired = self.request("/api/v1/pairing/exchange", payload={"code": "012345"})
        self.session = paired["token"]

    def serve(self, store):
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                FakeSupervisor(),
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=PairingManager(
                    "012345", token_factory=lambda: "temporary-session-token-with-128-bits"
                ),
                matrix_settings=store,
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(stop)
        host, port = server.server_address
        self.base_url = f"http://{host}:{port}"
        return server

    def put(self, payload, **kwargs):
        return self.request("/api/v1/matrix-settings", payload=payload, method="PUT", **kwargs)

    def test_reading_is_public_and_starts_from_the_config(self) -> None:
        status, body = self.request("/api/v1/matrix-settings")
        self.assertEqual(status, 200)
        self.assertEqual((body["revision"], body["source"]), (0, "config"))
        self.assertEqual(body["values"], self.config_values)
        self.assertEqual(len(body["parameters"]), 18)
        self.assertIn("cli_flag", body["parameters"][0])

    def test_saving_needs_control_access_and_the_current_revision(self) -> None:
        values = {**self.config_values, "led_brightness": 40}
        status, body = self.error(
            "/api/v1/matrix-settings", payload={"expected_revision": 0, "values": values}, method="PUT"
        )
        self.assertEqual(status, 401)
        self.assertFalse(self.path.exists())
        status, body = self.put({"expected_revision": 0, "values": values}, token=self.session)
        self.assertEqual((status, body["revision"], body["source"]), (200, 1, "stored"))
        status, body = self.error(
            "/api/v1/matrix-settings",
            payload={"expected_revision": 0, "values": values},
            method="PUT",
            token=self.session,
        )
        self.assertEqual((status, body["code"], body["current_revision"]), (409, "revision_conflict", 1))
        status, body = self.error(
            "/api/v1/matrix-settings",
            payload={"expected_revision": 1, "values": {"led_rows": 64}},
            method="PUT",
            token=self.session,
        )
        self.assertEqual((status, body["code"]), (400, "invalid_matrix_settings"))

    def test_an_unusable_file_is_reported_and_kept(self) -> None:
        self.path.write_text("{")
        status, body = self.request("/api/v1/matrix-settings")
        self.assertEqual(status, 200)
        self.assertTrue(body["error"])
        self.assertEqual(body["values"], self.config_values)
        status, body = self.error(
            "/api/v1/matrix-settings",
            payload={"expected_revision": 0, "values": self.config_values},
            method="PUT",
            token=self.session,
        )
        self.assertEqual((status, body["code"]), (503, "matrix_settings_unavailable"))
        self.assertEqual(self.path.read_text(), "{")

    def test_without_a_store_the_routes_are_unavailable(self) -> None:
        self.serve(None)
        status, body = self.error("/api/v1/matrix-settings")
        self.assertEqual((status, body["code"]), (503, "matrix_settings_unavailable"))


class OpenAccessTests(unittest.TestCase):
    """M4 criteria 6, 7, and 9 with pairing switched off (D-035, D-036)."""

    request = WebServiceTests.request
    error = PresetApiTests.error

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        state = Path(self.directory.name)
        registry = build_default_registry()
        self.matrix = MatrixSettingsStore(
            state / "matrix-settings.json",
            config_values=config_matrix_values({"led_gpio_mapping": "adafruit-hat-pwm"}),
        )
        self.factory = _ProcessFactory()
        self.supervisor = VisualizationSupervisor(
            registry,
            python_executable="/fixed/python",
            process_factory=self.factory,
            group_signaler=self.factory.signal,
            process_group_lookup=lambda pid: pid,
            matrix_settings=self.matrix.effective_values,
        )
        self.network = FakeNetworkClient()
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=self.network,
                pairing_manager=PairingManager("012345"),
                preset_store=PresetStore(
                    state / "fft-presets.json",
                    validate_structure=validate_launch_structure,
                ),
                bluetooth=BluetoothController(FakeBluetoothBackend([]), timer_factory=None),
                matrix_settings=self.matrix,
                require_pairing=False,
            ),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}"

    def tearDown(self) -> None:
        self.supervisor.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def save_matrix(self, **changes) -> dict:
        _, current = self.request("/api/v1/matrix-settings")
        _, body = self.request(
            "/api/v1/matrix-settings",
            payload={"expected_revision": current["revision"], "values": {**current["values"], **changes}},
            method="PUT",
        )
        return body

    def test_requests_without_credentials_control_visualizations(self) -> None:
        status, body = self.request("/api/v1/pairing/status")
        self.assertEqual(
            (status, body["authorized"], body["pairing_required"], body["temporary_session"]),
            (200, True, False, False),
        )
        status, body = self.request("/api/v1/run", payload={"visualization_id": "sorts", "parameters": {}})
        self.assertEqual((status, body["visualization_id"]), (200, "sorts"))
        self.assertEqual(self.request("/api/v1/runtime")[0], 200)
        self.assertEqual(self.request("/api/v1/stop", payload={})[0], 200)
        status, preset = self.request(
            "/api/v1/presets",
            payload={"name": "Open", "structure": WebServiceTests._structure_document()},
        )
        self.assertEqual(status, 201)
        self.assertEqual(self.request("/api/v1/presets")[0], 200)
        self.assertEqual(self.request("/api/v1/bluetooth")[0], 200)
        status, body = self.request("/api/v1/bluetooth/actions", payload={"action": "window.open"})
        self.assertEqual(status, 200)
        self.request("/api/v1/bluetooth/actions", payload={"action": "window.close"})
        self.assertEqual(self.save_matrix(led_brightness=40)["revision"], 1)
        status, _ = self.request(
            f"/api/v1/presets/{preset['preset_id']}", payload={"expected_revision": 1}, method="DELETE"
        )
        self.assertEqual(status, 200)

    def test_network_administration_gains_no_authority(self) -> None:
        # The helper checks the admin token itself; open access must not supply it.
        self.request("/api/v1/network/scan")
        self.request("/api/v1/network/provision", payload={"ssid": "home", "password": "secret"})
        self.assertEqual([token for _operation, _payload, token in self.network.requests], [None, None])
        self.request("/api/v1/network/scan", token="secret-token")
        self.assertEqual(self.network.requests[-1][2], "secret-token")

    def test_cross_site_mutations_are_refused(self) -> None:
        cases = (
            ("POST", "/api/v1/run", {"visualization_id": "sorts", "parameters": {}}),
            ("POST", "/api/v1/stop", {}),
            ("POST", "/api/v1/bluetooth/actions", {"action": "window.open"}),
            ("POST", "/api/v1/presets", {"name": "x", "structure": {}}),
            ("POST", "/api/v1/pairing/exchange", {"code": "012345"}),
            ("POST", "/api/v1/network/provision", {"ssid": "home"}),
            ("PUT", "/api/v1/matrix-settings", {"expected_revision": 0, "values": {}}),
            ("PUT", "/api/v1/programs/graph_traversal/files/render", {"expected_revision": 0, "document": {}}),
            ("DELETE", "/api/v1/programs/graph_traversal/files/render", None),
            ("PUT", "/api/v1/presets/0000000000000000", {}),
            ("DELETE", "/api/v1/presets/0000000000000000", {}),
        )
        for origin in ("http://example.invalid", "null", self.base_url.replace("http:", "https:")):
            for method, path, payload in cases:
                with self.subTest(origin=origin, method=method, path=path):
                    status, body = self.error(
                        path, payload=payload, method=method, headers={"Origin": origin}
                    )
                    self.assertEqual((status, body["error"]), (403, "cross-site requests are refused"))
        self.assertEqual(self.factory.calls, [])
        self.assertEqual(self.network.requests, [])
        self.assertEqual(self.matrix.snapshot()["revision"], 0)
        status, _ = self.request(
            "/api/v1/run",
            payload={"visualization_id": "sorts", "parameters": {}},
            headers={"Origin": self.base_url},
        )
        self.assertEqual(status, 200)

    def test_launches_refuse_matrix_settings_and_presets_refuse_parameters(self) -> None:
        status, body = self.error(
            "/api/v1/run", payload={"visualization_id": "sorts", "parameters": {"led_rows": 32}}
        )
        self.assertEqual(status, 400)
        self.assertIn("led_rows", body["error"])
        self.assertEqual(self.factory.calls, [])
        status, body = self.error(
            "/api/v1/presets",
            payload={
                "name": "Bright",
                "parameters": {"led_brightness": 60},
                "structure": WebServiceTests._structure_document(),
            },
        )
        # fft-analysis-window D-004: a preset refuses any parameters, these included.
        self.assertEqual((status, body["code"]), (400, "invalid_preset"))
        self.assertIn("parameters", body["error"])

    def test_saved_matrix_settings_apply_at_the_next_launch(self) -> None:
        self.save_matrix(led_brightness=40)
        self.request("/api/v1/run", payload={"visualization_id": "sorts", "parameters": {}})
        argv = self.factory.calls[-1]
        self.assertEqual(argv[argv.index("--led-brightness") + 1], "40")
        self.assertEqual(argv[argv.index("--led-gpio-mapping") + 1], "adafruit-hat-pwm")
        _, status = self.request("/api/v1/status")
        self.assertEqual(status["matrix_settings"]["led_brightness"], 40)
        self.assertEqual(status["last_visualization_id"], "sorts")
        self.save_matrix(led_brightness=70)
        _, status = self.request("/api/v1/status")
        self.assertEqual(status["matrix_settings"]["led_brightness"], 40)  # running keeps its values
        self.request("/api/v1/run", payload={"visualization_id": "sorts", "parameters": {}})
        argv = self.factory.calls[-1]
        self.assertEqual(argv[argv.index("--led-brightness") + 1], "70")

    def test_fft_launch_options_are_only_the_analyzer_settings(self) -> None:
        # M5 slice 1 criterion 2 (D-050): theme, gradient, and overflow live in each
        # layer's settings, so /run refuses them by name and nothing is launched.
        # fft-analysis-window D-001 adds the analysis window.
        _, body = self.request("/api/v1/visualizations")
        fft = next(item for item in body["visualizations"] if item["id"] == "fft")
        self.assertEqual(
            [parameter["name"] for parameter in fft["parameters"]],
            ["audio_source", "analysis_window", "analysis_method", "analysis_step",
            "window_cycles",
        ],
        )
        window = fft["parameters"][1]
        self.assertEqual(
            (window["type"], window["default"], window["choices"], window["cli_flag"]),
            ("int", 512, [512, 1024, 2048, 4096, 8192], "--analysis-window"),
        )
        for value in (1000, "2048", True):
            with self.subTest(analysis_window=value):
                status, error = self.error(
                    "/api/v1/run",
                    payload={"visualization_id": "fft", "parameters": {"analysis_window": value}},
                )
                self.assertEqual(status, 400)
                self.assertIn("analysis_window", error["error"])
        for name, value in (("theme", "warm"), ("gradient", True), ("overflow", False)):
            with self.subTest(name=name):
                status, error = self.error(
                    "/api/v1/run",
                    payload={"visualization_id": "fft", "parameters": {name: value}},
                )
                self.assertEqual(status, 400)
                self.assertIn(name, error["error"])
        self.assertEqual(self.factory.calls, [])

    def test_visualization_list_carries_no_matrix_settings(self) -> None:
        _, body = self.request("/api/v1/visualizations")
        by_id = {item["id"]: item for item in body["visualizations"]}
        self.assertEqual(by_id["system_info"]["parameters"], [])
        for item in body["visualizations"]:
            for parameter in item["parameters"]:
                with self.subTest(program=item["id"], parameter=parameter["name"]):
                    self.assertFalse(parameter["name"].startswith("led_"))
                    self.assertTrue(parameter["cli_flag"].startswith("--"))


class ProgramFilesApiTests(unittest.TestCase):
    """M4b criteria 1, 3, and 4 over HTTP with a real supervisor (D-044, D-047)."""

    request = WebServiceTests.request
    error = PresetApiTests.error
    PATH = "/api/v1/programs/graph_traversal/files/render"

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        registry = build_default_registry()
        self.files = ProgramFileStore(registry, Path(self.directory.name) / "program-files")
        self.factory = _ProcessFactory()
        self.supervisor = VisualizationSupervisor(
            registry,
            python_executable="/fixed/python",
            process_factory=self.factory,
            group_signaler=self.factory.signal,
            process_group_lookup=lambda pid: pid,
            program_files=self.files.launch_files,
        )
        self.addCleanup(self.supervisor.stop)
        self.serve(self.files, require_pairing=False)

    def serve(self, store, *, require_pairing):
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=PairingManager("012345"),
                program_files=store,
                require_pairing=require_pairing,
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(stop)
        host, port = server.server_address
        self.base_url = f"http://{host}:{port}"

    def edited(self, document, **changes):
        return {**document, **changes}

    def test_save_then_every_launch_gets_the_override(self) -> None:
        status, snapshot = self.request(self.PATH)
        self.assertEqual((status, snapshot["revision"], snapshot["source"]), (200, 0, "default"))
        self.assertEqual(snapshot["document"], snapshot["default"])
        self.assertIn("fields", snapshot)
        document = self.edited(snapshot["document"], node_size=2)
        status, saved = self.request(
            self.PATH, payload={"expected_revision": 0, "document": document}, method="PUT"
        )
        self.assertEqual((status, saved["revision"], saved["source"]), (200, 1, "stored"))
        status, body = self.error(
            self.PATH, payload={"expected_revision": 0, "document": document}, method="PUT"
        )
        self.assertEqual((status, body["code"], body["current_revision"]), (409, "revision_conflict", 1))
        status, body = self.error(
            self.PATH,
            payload={"expected_revision": 1, "document": self.edited(document, node_size=9)},
            method="PUT",
        )
        self.assertEqual((status, body["code"]), (400, "invalid_program_file"))
        self.assertIn("node_size", body["error"])
        # /run is unchanged: the launch reads the store itself.
        self.request("/api/v1/run", payload={"visualization_id": "graph_traversal", "parameters": {}})
        self.assertEqual(json.loads(self.factory.environments[-1][PROGRAM_CONFIG_ENVIRONMENT]), document)
        _, status_body = self.request("/api/v1/status")
        self.assertEqual(status_body["program_files"], {"render": 1})
        self.request("/api/v1/run", payload={"visualization_id": "sorts", "parameters": {}})
        self.assertNotIn(PROGRAM_CONFIG_ENVIRONMENT, self.factory.environments[-1])
        self.assertEqual(self.request("/api/v1/status")[1]["program_files"], {})

    def test_an_unusable_file_launches_the_default_and_can_be_removed(self) -> None:
        status, body = self.error(self.PATH, method="DELETE")
        self.assertEqual((status, body["code"]), (409, "program_file_usable"))
        path = self.files.directory / "graph_traversal.render.json"
        path.parent.mkdir()
        path.write_text("not json")
        status, snapshot = self.request(self.PATH)
        self.assertEqual((status, snapshot["revision"]), (200, None))
        self.assertIn("not valid JSON", snapshot["error"])
        status, body = self.error(
            self.PATH, payload={"expected_revision": 0, "document": snapshot["default"]}, method="PUT"
        )
        self.assertEqual((status, body["code"]), (503, "program_file_unavailable"))
        self.request("/api/v1/run", payload={"visualization_id": "graph_traversal", "parameters": {}})
        self.assertNotIn(PROGRAM_CONFIG_ENVIRONMENT, self.factory.environments[-1])
        self.assertEqual(self.request("/api/v1/status")[1]["program_files"], {"render": None})
        self.assertEqual(path.read_text(), "not json")
        # Like /stop, a body is optional but must be JSON when sent (review finding 5).
        request = urllib.request.Request(self.base_url + self.PATH, data=b"x", method="DELETE")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=2)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()
        self.assertTrue(path.exists())
        status, snapshot = self.request(self.PATH, payload={}, method="DELETE")
        self.assertEqual((status, snapshot["revision"], snapshot["error"]), (200, 0, None))
        self.assertFalse(path.exists())

    def test_unknown_paths_are_not_found(self) -> None:
        for path in (
            "/api/v1/programs/sorts/files/render",
            "/api/v1/programs/graph_traversal/files/other",
            "/api/v1/programs/graph_traversal/files",
            "/api/v1/programs/graph_traversal/files/render/extra",
            "/api/v1/programs/../files/render",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.error(path)[0], 404)

    def test_saving_needs_control_access_when_pairing_is_on(self) -> None:
        self.serve(self.files, require_pairing=True)
        self.assertEqual(self.request(self.PATH)[0], 200)
        _, snapshot = self.request(self.PATH)
        for method, payload in (
            ("PUT", {"expected_revision": 0, "document": snapshot["default"]}),
            ("DELETE", None),
        ):
            with self.subTest(method=method):
                self.assertEqual(self.error(self.PATH, payload=payload, method=method)[0], 401)
        self.assertFalse(self.files.directory.exists())

    HOME_PATH = "/api/v1/programs/flight_tracker/files/home"

    def test_the_home_location_is_read_only_with_control_access(self) -> None:
        # flight-tracker D-013: the one private file; the others stay public.
        self.serve(self.files, require_pairing=True)
        status, body = self.error(self.HOME_PATH)
        self.assertEqual((status, body["error"]), (401, "invalid or missing control session"))
        self.assertEqual(self.request(self.PATH)[0], 200)
        status, snapshot = self.request(self.HOME_PATH, token="secret-token")
        self.assertEqual((status, snapshot["document"]), (200, {"latitude": None, "longitude": None}))
        self.assertEqual(self.error("/api/v1/programs/flight_tracker/files/other")[0], 404)

    def test_a_saved_home_reaches_the_launch_only_through_the_environment(self) -> None:
        # flight-tracker M3 criterion 2: never in argv or the public status.
        home = {"latitude": 10.04, "longitude": 20.07}
        status, saved = self.request(self.HOME_PATH, payload={"expected_revision": 0, "document": home}, method="PUT")
        self.assertEqual((status, saved["revision"]), (200, 1))
        status, body = self.error(
            self.HOME_PATH, payload={"expected_revision": 1, "document": {"latitude": 91, "longitude": 0}}, method="PUT"
        )
        self.assertEqual((status, body["code"]), (400, "invalid_program_file"))
        self.request("/api/v1/run", payload={"visualization_id": "flight_tracker", "parameters": {}})
        self.assertEqual(json.loads(self.factory.environments[-1][PROGRAM_CONFIG_ENVIRONMENT]), home)
        argv = " ".join(self.factory.calls[-1])
        _, status_body = self.request("/api/v1/status")
        for exact in ("10.04", "20.07"):
            self.assertNotIn(exact, argv)
            self.assertNotIn(exact, json.dumps(status_body))
        self.assertEqual(status_body["program_files"], {"home": 1})

    def test_only_the_flight_tracker_page_allows_the_tile_and_search_hosts(self) -> None:
        # flight-tracker D-017 (tiles) and D-022 (place search).
        status, headers, _body = WebServiceTests.request_raw(self, "/programs/flight_tracker")
        self.assertEqual(status, 200)
        self.assertEqual(
            headers["Content-Security-Policy"],
            PAGE_CONTENT_SECURITY_POLICY.replace(
                "img-src 'self' data:", "img-src 'self' data: https://tile.openstreetmap.org"
            ).replace("connect-src 'self'", "connect-src 'self' https://nominatim.openstreetmap.org"),
        )
        # The literal text, so a reworded base policy can't make both replaces no-ops.
        self.assertIn("connect-src 'self' https://nominatim.openstreetmap.org;", headers["Content-Security-Policy"])
        self.assertIn("img-src 'self' data: https://tile.openstreetmap.org;", headers["Content-Security-Policy"])
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        for path in ("/programs/sorts", "/programs/graph_traversal", "/", "/telemetry"):
            with self.subTest(path=path):
                _status, headers, _body = WebServiceTests.request_raw(self, path)
                self.assertEqual(headers["Content-Security-Policy"], PAGE_CONTENT_SECURITY_POLICY)
        self.assertEqual(PROGRAM_PAGE_IMAGE_HOSTS, {"flight_tracker": "https://tile.openstreetmap.org"})
        self.assertEqual(PROGRAM_PAGE_CONNECT_HOSTS, {"flight_tracker": "https://nominatim.openstreetmap.org"})

    def test_without_a_store_the_routes_are_unavailable(self) -> None:
        self.serve(None, require_pairing=False)
        status, body = self.error(self.PATH)
        self.assertEqual((status, body["code"]), (503, "program_file_unavailable"))


class HostAllowlistTests(unittest.TestCase):
    """quick-items M5 criteria 1 to 5 and 7 over real sockets (D-026, D-027, D-029)."""

    HOME_PATH = ProgramFilesApiTests.HOME_PATH
    REFUSED = (
        ("GET", "/", None),
        ("GET", "/static/app.css", None),
        ("GET", "/setup", None),
        ("GET", "/healthz", None),
        ("GET", "/api/v1/status", None),
        ("GET", "/api/v1/runtime", None),
        ("GET", HOME_PATH, None),
        ("POST", "/api/v1/run", {"visualization_id": "sorts", "parameters": {}}),
        ("POST", "/api/v1/stop", {}),
        ("PUT", HOME_PATH, {"expected_revision": 0, "document": {"latitude": 1.5, "longitude": 2.5}}),
        ("PATCH", "/api/v1/presets/abc", {}),
        ("DELETE", HOME_PATH, None),
    )

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        registry = build_default_registry()
        self.files = ProgramFileStore(registry, Path(self.directory.name) / "program-files")
        self.factory = _ProcessFactory()
        self.supervisor = VisualizationSupervisor(
            registry,
            python_executable="/fixed/python",
            process_factory=self.factory,
            group_signaler=self.factory.signal,
            process_group_lookup=lambda pid: pid,
            program_files=self.files.launch_files,
        )
        self.addCleanup(self.supervisor.stop)
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(
                self.supervisor,
                api_token="secret-token",
                network_client=FakeNetworkClient(),
                pairing_manager=PairingManager("012345"),
                program_files=self.files,
                require_pairing=False,
                allowed_hosts=allowed_host_names("raspberrypi", ("raspberrypi.lan",)),
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(stop)
        self.port = server.server_address[1]

    def send(self, method, path, *, hosts=("127.0.0.1",), payload=None, headers=None):
        """One request with exactly the given Host headers (none, one, or several)."""

        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for host in hosts:
                connection.putheader("Host", host)
            for name, value in (headers or {}).items():
                connection.putheader(name, value)
            body = None if payload is None else json.dumps(payload).encode("utf-8")
            if body is not None or method != "GET":
                connection.putheader("Content-Type", "application/json")
                connection.putheader("Content-Length", str(len(body or b"")))
            connection.endheaders(body)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_a_foreign_host_reaches_no_route_and_changes_nothing(self) -> None:
        # Criterion 1: a rebinding page sends its own name, with a matching Origin.
        for host in ("evil.example", "evil.example:%d" % self.port, "raspberrypi.evil.example"):
            for method, path, payload in self.REFUSED:
                with self.subTest(host=host, method=method, path=path):
                    status, _headers, body = self.send(
                        method,
                        path,
                        hosts=(host,),
                        payload=payload,
                        headers={"Origin": f"http://{host}"},
                    )
                    self.assertEqual(status, 421)
                    self.assertIn("access.allowed_hosts", json.loads(body)["error"])
        self.assertEqual(self.factory.calls, [])
        self.assertFalse(self.files.directory.exists())

    def test_a_missing_or_repeated_host_is_a_bad_request(self) -> None:
        # Criterion 2.
        for hosts in ((), ("",), ("127.0.0.1", "127.0.0.1"), ("127.0.0.1", "evil.example")):
            with self.subTest(hosts=hosts):
                status, _headers, body = self.send("GET", "/api/v1/status", hosts=hosts)
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(body), {"error": "exactly one Host header is required"})

    def test_addresses_and_own_names_still_work(self) -> None:
        # Criteria 3 and 4.
        for host in (
            f"127.0.0.1:{self.port}",
            "192.168.50.1:8080",
            "[::1]:8080",
            "localhost",
            "raspberrypi",
            "RaspberryPi.Local.:8080",
            "raspberrypi.lan",
        ):
            with self.subTest(host=host):
                self.assertEqual(self.send("GET", "/api/v1/status", hosts=(host,))[0], 200)
        status, _headers, body = self.send("GET", "/healthz")
        self.assertEqual((status, json.loads(body)), (200, {"status": "ok"}))
        status, _headers, _body = self.send(
            "PUT",
            self.HOME_PATH,
            hosts=("raspberrypi.local",),
            payload={"expected_revision": 0, "document": {"latitude": 1.5, "longitude": 2.5}},
            headers={"Origin": "http://raspberrypi.local"},
        )
        self.assertEqual(status, 200)

    def test_captive_probes_redirect_to_the_connected_address_whatever_the_host(self) -> None:
        # Criterion 5: the probe names the OS vendor's host, never an allowed one.
        for path in ("/generate_204", "/hotspot-detect.html", "/connecttest.txt", "/ncsi.txt"):
            for host in ("connectivitycheck.gstatic.com", "captive.apple.com", "127.0.0.1"):
                with self.subTest(path=path, host=host):
                    status, headers, _body = self.send("GET", path, hosts=(host,))
                    self.assertEqual(status, 302)
                    self.assertEqual(headers["Location"], f"http://127.0.0.1:{self.port}/setup")
        # Only GET is exempt.
        self.assertEqual(self.send("POST", "/generate_204", hosts=("evil.example",), payload={})[0], 421)

    def test_the_service_answers_its_hostname_local_name_and_configured_names(self) -> None:
        # Criterion 3: the one place main() builds the list (review finding 1).
        config = ControllerConfig(allowed_hosts=("raspberrypi.lan",))
        self.assertEqual(
            allowed_hosts_for_config(config, "raspberrypi"),
            {"raspberrypi", "raspberrypi.local", "raspberrypi.lan"},
        )
        with mock.patch("matrix_controller.web_service.socket.gethostname", return_value="matrix"):
            self.assertEqual(
                allowed_hosts_for_config(ControllerConfig()), {"matrix", "matrix.local"}
            )

    def test_the_origin_check_still_refuses_another_site_on_an_allowed_host(self) -> None:
        # Criterion 7: the allowlist adds to the Origin check and replaces nothing.
        status, _headers, body = self.send(
            "POST",
            "/api/v1/stop",
            hosts=("raspberrypi.local",),
            payload={},
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual((status, json.loads(body)), (403, {"error": "cross-site requests are refused"}))


if __name__ == "__main__":
    unittest.main()
