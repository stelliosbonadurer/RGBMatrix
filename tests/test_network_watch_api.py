"""Global network observation API and controller lifecycle, with no LAN scans."""

from contextlib import ExitStack, redirect_stdout
import copy
from http.server import ThreadingHTTPServer
import http.client
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from matrix_controller import web_service
from matrix_controller.controller_config import ControllerConfig
from matrix_controller.network_watch import NetworkWatchService
from matrix_controller.pairing import PairingManager
from matrix_controller.runtime_transport import RuntimeRunMismatch
from my_programs.network_watcher.discovery import Interface, ScanResult, Sighting
from my_programs.network_watcher.history import open_history

MAC = "02:00:00:00:00:02"
ACTION_PATH = "/api/v1/network-watcher/actions"
READ_PATH = "/api/v1/network-watcher"


def mark(iphone=True):
    return {"action": "mark_iphone", "args": {"mac": MAC, "iphone": iphone}}


class FakeWatch:
    def __init__(self):
        self.state = {"enabled": True, "running": True, "stale": False, "scans": 7,
                      "count": 1, "devices": [{"mac": MAC, "marked_iphone": False}]}
        self.marks = []
        self.reads = 0

    def set_alert_on_join(self, enabled):
        self.state["alert_on_join"] = enabled

    def snapshot(self):
        self.reads += 1
        return copy.deepcopy(self.state)

    def mark_iphone(self, mac, iphone):
        self.marks.append((mac, iphone))
        if mac != MAC:
            return False
        self.state["devices"][0]["marked_iphone"] = iphone
        return True


class NetworkWatchApiTests(unittest.TestCase):
    def server(self, watcher, *, require_pairing=True, supervisor=None):
        self.supervisor = supervisor or Mock()
        handler = web_service.build_handler(
            self.supervisor, api_token="test-token", require_pairing=require_pairing,
            pairing_manager=PairingManager("123456", token_factory=lambda: "test-session-token"),
            network_watcher=watcher,
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=.01), daemon=True)
        thread.start()
        def cleanup():
            server.shutdown()
            server.server_close()
            thread.join(2)
        self.addCleanup(cleanup)
        self.address = server.server_address

    def request(self, path, *, payload=None, token=None, headers=None):
        connection = http.client.HTTPConnection(*self.address, timeout=2)
        request_headers = dict(headers or {})
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
        try:
            connection.request("GET" if payload is None else "POST", path,
                               body=None if payload is None else json.dumps(payload), headers=request_headers)
            response = connection.getresponse()
            content_type = response.getheader("Content-Type", "")
            data = response.read().decode()
            return response.status, json.loads(data) if "application/json" in content_type else data
        finally:
            connection.close()

    def test_observation_reads_are_independent_of_idle_or_other_program(self):
        watcher = FakeWatch()
        supervisor = Mock()
        self.server(watcher, supervisor=supervisor)
        for program in (None, "fft", "sorts"):
            supervisor.status.return_value = {"visualization_id": program}
            for _ in range(2):
                status, state = self.request(READ_PATH, token="test-token")
                self.assertEqual((status, state["scans"], state["count"]), (200, 7, 1))
        self.assertEqual(watcher.reads, 6)
        self.assertEqual(supervisor.mock_calls, [])

    def test_read_and_mark_require_control_authorization(self):
        watcher = FakeWatch()
        self.server(watcher)
        for token in (None, "wrong"):
            self.assertEqual(self.request(READ_PATH, token=token)[0], 401)
            self.assertEqual(self.request(ACTION_PATH, payload=mark(), token=token)[0], 401)
        self.assertEqual(watcher.reads, 0)
        self.assertEqual(watcher.marks, [])
        self.assertEqual(self.request(READ_PATH, token="test-token")[0], 200)
        self.assertEqual(self.request(ACTION_PATH, payload=mark(), token="test-token")[0], 200)

    def test_open_control_mode_allows_reads_and_marks(self):
        watcher = FakeWatch()
        self.server(watcher, require_pairing=False)
        self.assertEqual(self.request(READ_PATH)[0], 200)
        status, state = self.request(ACTION_PATH, payload=mark())
        self.assertEqual(status, 200)
        self.assertTrue(state["devices"][0]["marked_iphone"])
        self.assertTrue(self.request(READ_PATH)[1]["devices"][0]["marked_iphone"])

    def test_malformed_and_unknown_actions_do_not_mutate(self):
        watcher = FakeWatch()
        self.server(watcher, require_pairing=False)
        invalid = [
            {}, [], {"action": "scan", "args": {}},
            {"action": "mark_iphone"}, {**mark(), "extra": True},
            {"action": "mark_iphone", "args": None},
            {"action": "mark_iphone", "args": {"mac": MAC}},
            {"action": "mark_iphone", "args": {"mac": MAC, "iphone": 1}},
            {"action": "mark_iphone", "args": {"mac": None, "iphone": True}},
            {"action": "mark_iphone", "args": {"mac": "", "iphone": True}},
            {"action": "mark_iphone", "args": {"mac": "a" * 33, "iphone": True}},
            {"action": "mark_iphone", "args": {"mac": MAC, "iphone": True, "extra": 1}},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertEqual(self.request(ACTION_PATH, payload=payload)[0], 400)
        self.assertEqual(watcher.marks, [])
        payload = {"action": "mark_iphone", "args": {"mac": "02:00:00:00:00:99", "iphone": True}}
        self.assertEqual(self.request(ACTION_PATH, payload=payload)[0], 404)

    def test_join_alert_setting(self):
        watcher = FakeWatch()
        self.server(watcher)
        payload = {"action": "alert_on_join", "args": {"enabled": True}}
        self.assertEqual(self.request(ACTION_PATH, payload=payload)[0], 401)
        for args in ({}, None, {"enabled": 1}, {"enabled": True, "mac": MAC}):
            self.assertEqual(self.request(ACTION_PATH, payload={**payload, "args": args}, token="test-token")[0], 400)
        self.assertNotIn("alert_on_join", watcher.state)
        self.assertTrue(self.request(ACTION_PATH, payload=payload, token="test-token")[1]["alert_on_join"])

    def test_foreign_origin_cannot_mutate_in_open_mode(self):
        watcher = FakeWatch()
        self.server(watcher, require_pairing=False)
        status, _ = self.request(ACTION_PATH, payload=mark(), headers={"Origin": "https://foreign.invalid"})
        self.assertEqual(status, 403)
        self.assertEqual(watcher.marks, [])

    def test_absent_service_returns_503(self):
        self.server(None, require_pairing=False)
        self.assertEqual(self.request(READ_PATH)[0], 503)
        self.assertEqual(self.request(ACTION_PATH, payload=mark())[0], 503)

    def test_real_service_marks_are_durable_without_starting_a_scanner(self):
        with tempfile.TemporaryDirectory() as directory:
            scanner = Mock()
            scanner.scan.return_value = ScanResult(
                Interface("wlan0", "192.0.2.1", 24, "02:00:00:00:00:01"),
                "192.0.2.0/24", 253, [Sighting("192.0.2.2", MAC)], 7,
            )
            service = NetworkWatchService(Path(directory), Path(directory) / "runtime", scanner=scanner,
                                          identify=lambda ips: {}, out=lambda line: None)
            try:
                service._watcher.scan_once()
                self.server(service, require_pairing=False)
                status, state = self.request(ACTION_PATH, payload=mark())
                self.assertEqual(status, 200)
                self.assertTrue(state["devices"][0]["marked_iphone"])
                self.assertTrue(self.request(READ_PATH)[1]["devices"][0]["marked_iphone"])
                history = open_history(lambda line: None, directory, controller_owned=True)
                try:
                    self.assertTrue(history.load()[MAC]["marked_iphone"])
                finally:
                    history.close()
                scanner.scan.assert_called_once_with()
            finally:
                service.stop()

    def test_panel_stop_names_its_run_and_reports_a_replacement(self):
        supervisor = Mock()
        supervisor.stop_run.return_value = {"state": "idle", "visualization_id": None}
        self.server(FakeWatch(), supervisor=supervisor)
        path = "/api/v1/network-watcher/panel/stop"
        self.assertEqual(self.request(path, payload={"run_id": 3})[0], 401)
        for payload in ({}, {"run_id": None}, {"run_id": True}, {"run_id": 3, "extra": 1}):
            self.assertEqual(self.request(path, payload=payload, token="test-token")[0], 400)
        supervisor.stop_run.assert_not_called()
        self.assertEqual(self.request(path, payload={"run_id": 3}, token="test-token")[0], 200)
        supervisor.stop_run.assert_called_once_with("network_watcher", 3)
        supervisor.stop_run.side_effect = RuntimeRunMismatch("replaced")
        status, body = self.request(path, payload={"run_id": 3}, token="test-token")
        self.assertEqual(status, 409)
        self.assertIn("panel program changed", body["error"])
        supervisor.stop.assert_not_called()

    def test_both_page_routes_and_module_dependencies_are_served(self):
        self.server(FakeWatch())
        for path in ("/network-watcher", "/programs/network_watcher"):
            status, page = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn('id="watcher-devices"', page)
            self.assertIn('src="/static/js/network_watch.js"', page)
            self.assertIn("Show on panel", page)
        status, page = self.request("/programs/network_watcher/display")
        self.assertEqual(status, 200)
        self.assertIn('id="options"', page)
        for path in ("/static/js/network_watch.js", "/static/js/network_watch_model.js",
                     "/static/js/api.js", "/static/js/ui.js", "/static/app.css"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(self.supervisor.mock_calls, [])


class NetworkWatchStartupTests(unittest.TestCase):
    def run_main(self, *, flags=(), disabled_in_config=False, fail_serving=False):
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {}, clear=False))
            stack.enter_context(patch("sys.argv", ["web_service", "--host", "127.0.0.1", *flags]))
            stack.enter_context(patch.object(web_service, "load_controller_config", return_value=ControllerConfig(
                network_watcher_enabled=not disabled_in_config,
            )))
            stack.enter_context(patch.object(web_service, "_read_token", return_value=None))
            stack.enter_context(patch.object(web_service, "ensure_boot_code", return_value="123456"))
            stack.enter_context(patch.object(web_service, "_source_commit", return_value="a" * 40))
            stack.enter_context(patch.object(web_service.signal, "signal"))
            classes = {}
            for name in ("MatrixSettingsStore", "ProgramFileStore", "VisualizationSupervisor", "FrameRateSampler",
                         "BluetoothController", "DbusBluetoothBackend", "NetworkWatchService", "ThreadingHTTPServer",
                         "LibraryStore", "FrameRateHistory", "NetworkClient"):
                classes[name] = stack.enter_context(patch.object(web_service, name))
            stack.enter_context(patch.object(web_service, "build_handler"))
            watcher = classes["NetworkWatchService"].return_value
            watcher.snapshot_path = Path("/tmp/network-watch-test.json")
            server = classes["ThreadingHTTPServer"].return_value
            supervisor = classes["VisualizationSupervisor"].return_value
            order = []
            watcher.start.side_effect = lambda: order.append("watch.start")
            watcher.stop.side_effect = lambda: order.append("watch.stop")
            def boot(*args):
                self.assertEqual(os.environ["RGB_MATRIX_NETWORK_WATCH_SNAPSHOT"], str(watcher.snapshot_path))
                order.append("panel.start")
            supervisor.start.side_effect = boot
            if fail_serving:
                server.serve_forever.side_effect = RuntimeError("serve failed")
            with redirect_stdout(io.StringIO()):
                if fail_serving:
                    with self.assertRaisesRegex(RuntimeError, "serve failed"):
                        web_service.main()
                else:
                    self.assertEqual(web_service.main(), 0)
            self.assertNotIn("RGB_MATRIX_NETWORK_WATCH_SNAPSHOT", os.environ)
            watcher.start.assert_called_once_with()
            watcher.stop.assert_called_once_with()
            supervisor.stop.assert_called_once_with()
            server.server_close.assert_called_once_with()
            return classes["NetworkWatchService"].call_args.kwargs, order

    def test_watcher_starts_before_boot_display_and_stops_on_exit(self):
        settings, order = self.run_main()
        self.assertEqual(order, ["watch.start", "panel.start", "watch.stop"])
        self.assertTrue(settings["enabled"])
        self.assertEqual((settings["interval"], settings["forget_minutes"]), (60, 10))

    def test_watcher_stops_when_http_server_raises(self):
        _, order = self.run_main(fail_serving=True)
        self.assertEqual(order[-1], "watch.stop")

    def test_disable_flag_and_configuration_are_passed_to_service(self):
        settings, _ = self.run_main(flags=("--no-network-watcher",))
        self.assertFalse(settings["enabled"])
        settings, _ = self.run_main(disabled_in_config=True)
        self.assertFalse(settings["enabled"])

    def test_no_boot_display_still_starts_network_observation(self):
        _, order = self.run_main(flags=("--no-boot-display",))
        self.assertEqual(order, ["watch.start", "watch.stop"])


if __name__ == "__main__":
    unittest.main()
