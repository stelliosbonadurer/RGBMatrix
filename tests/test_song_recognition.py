"""The saved Song recognition switch (ADR-0011): store, route, launch, and live change."""

from __future__ import annotations

import os
import stat
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from matrix_controller.pairing import PairingManager
from matrix_controller.registry import build_default_registry
from matrix_controller.runtime_transport import (
    SONG_RECOGNITION_ENVIRONMENT,
    RuntimeControlClient,
    RuntimeEndpoint,
    RuntimeNotReady,
    RuntimeUnavailable,
)
from matrix_controller.song_recognition import SongRecognitionStore, song_recognition_status
from matrix_controller.supervisor import VisualizationSupervisor
from matrix_controller.web_service import build_handler
from tests.test_supervisor import FakeProcessFactory
from tests.test_web_service import WebServiceTests


class Supervisor:
    """Only what the route uses."""

    def __init__(self) -> None:
        self.running, self.sent, self.reply = "fft", [], {"state": "listening"}

    def status(self) -> dict:
        return {"visualization_id": self.running, "run_id": 3,
                "state": "running" if self.running else "idle"}

    def runtime_song_recognition(self, enabled, *, run_id=None):
        self.sent.append((enabled, run_id))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state" / "song-recognition.json"
        self.store = SongRecognitionStore(self.path)

    def test_off_until_turned_on_and_kept_across_restarts(self) -> None:
        self.assertFalse(self.store.enabled())
        self.store.set(True)
        self.assertTrue(SongRecognitionStore(self.path).enabled())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.store.set(False)
        self.assertFalse(self.store.enabled())

    def test_anything_but_a_saved_true_is_off(self) -> None:
        self.path.parent.mkdir()
        for text in (b"", b"{", b"\xff", b"[]", b"true", b'{"enabled": 1}', b'{"enabled": "true"}'):
            with self.subTest(text=text):
                self.path.write_bytes(text)
                self.assertFalse(self.store.enabled())
        self.store.set(True)  # and a broken file doesn't stick
        self.assertTrue(self.store.enabled())

    def test_the_status_gives_a_running_fft_the_saved_switch(self) -> None:
        supervisor = Supervisor()
        self.assertEqual(song_recognition_status(self.store, supervisor),
                         {"enabled": False, "state": "listening"})
        self.store.set(True)
        song_recognition_status(self.store, supervisor)
        self.assertEqual(supervisor.sent, [(False, 3), (True, 3)])
        for reply, state in ((RuntimeNotReady("x"), "starting"), (RuntimeUnavailable("x"), "unknown"),
                             ({}, "unknown"), (None, "unknown"), ({"state": 4}, "unknown")):
            with self.subTest(state=state, reply=reply):
                supervisor.reply = reply
                self.assertEqual(song_recognition_status(self.store, supervisor)["state"], state)
        for running in (None, "sorts"):
            supervisor.running, supervisor.sent = running, []
            self.assertEqual(song_recognition_status(self.store, supervisor),
                             {"enabled": True, "state": "not_running"})
            self.assertEqual(supervisor.sent, [])


class RouteTests(unittest.TestCase):
    request = WebServiceTests.request
    PATH = "/api/v1/song-recognition"

    def serve(self, store) -> None:
        self.supervisor = Supervisor()
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(
            self.supervisor, api_token="secret-token",
            pairing_manager=PairingManager("123456"), song_recognition=store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base_url = "http://%s:%d" % server.server_address

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = SongRecognitionStore(Path(directory.name) / "song.json")
        self.serve(self.store)

    def refused(self, **kwargs) -> int:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(self.PATH, **kwargs)
        caught.exception.close()
        return caught.exception.code

    def test_read_and_change(self) -> None:
        _, body = self.request(self.PATH, token="secret-token")
        self.assertEqual(body, {"enabled": False, "state": "listening"})
        for enabled in (True, False):
            _, body = self.request(self.PATH, method="PUT", payload={"enabled": enabled},
                                   token="secret-token")
            self.assertEqual((body["enabled"], self.store.enabled()), (enabled, enabled))
            self.assertEqual(self.supervisor.sent[-1], (enabled, 3))
        _, index = self.request("/api/v1")
        for method in ("GET", "PUT"):
            self.assertIn(f"{method} {self.PATH}", index["endpoints"])

    def test_refusals_change_nothing(self) -> None:
        self.assertEqual(self.refused(), 401)
        self.assertEqual(self.refused(method="PUT", payload={"enabled": True}), 401)
        for payload in ({}, {"enabled": 1}, {"enabled": "on"}, {"enabled": True, "more": 1}):
            with self.subTest(payload=payload):
                self.assertEqual(
                    self.refused(method="PUT", payload=payload, token="secret-token"), 400)
        self.assertEqual(self.refused(method="PUT", payload={"enabled": True}, token="secret-token",
                                      headers={"Origin": "https://evil.example"}), 403)
        with mock.patch.object(self.store, "set", side_effect=OSError):
            self.assertEqual(self.refused(method="PUT", payload={"enabled": True},
                                          token="secret-token"), 503)
        self.assertFalse(self.store.enabled())
        self.assertEqual(self.supervisor.sent, [])
        self.serve(None)
        self.assertEqual(self.refused(token="secret-token"), 503)


class SupervisorTests(unittest.TestCase):
    def supervisor(self, **options) -> VisualizationSupervisor:
        factory = self.factory = FakeProcessFactory()
        supervisor = VisualizationSupervisor(
            build_default_registry(), python_executable="/fixed/python",
            process_factory=factory, process_group_lookup=lambda pid: pid,
            group_signaler=lambda group, _signum: setattr(
                next(p for p in factory.processes if p.pid == group), "returncode", 0),
            **options)
        self.addCleanup(supervisor.stop)
        return supervisor

    def test_each_launch_reads_the_switch_and_never_inherits_one(self) -> None:
        enabled = True
        with mock.patch.dict(os.environ, {SONG_RECOGNITION_ENVIRONMENT: "1"}):
            supervisor = self.supervisor(song_recognition=lambda: enabled)
            supervisor.start("fft")
            enabled = False
            supervisor.start("fft")
            environments = [kwargs["env"] for _argv, kwargs in self.factory.calls]
            self.assertEqual(environments[0][SONG_RECOGNITION_ENVIRONMENT], "1")
            self.assertNotIn(SONG_RECOGNITION_ENVIRONMENT, environments[1])
            self.supervisor().start("fft")
            self.assertNotIn(SONG_RECOGNITION_ENVIRONMENT, self.factory.calls[0][1]["env"])

    def test_a_running_child_gets_the_change(self) -> None:
        supervisor = self.supervisor()
        run = supervisor.start("fft")
        if not supervisor.status()["runtime_control"]["available"]:
            self.skipTest("Unix-domain sockets unavailable")
        with self.assertRaises(RuntimeNotReady):
            supervisor.runtime_song_recognition(True, run_id=run.run_id)
        environment = self.factory.calls[0][1]["env"]
        endpoint = RuntimeEndpoint(
            Path(environment["RGB_MATRIX_RUNTIME_SOCKET"]), environment["RGB_MATRIX_RUN_ID"],
            environment["RGB_MATRIX_RUNTIME_TOKEN"])
        requests, stop = [], threading.Event()

        def handler(operation, payload):
            requests.append((operation, payload))
            return {"state": "found"}

        thread = threading.Thread(target=RuntimeControlClient(endpoint).serve, args=(handler,),
                                  kwargs={"stop_event": stop}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(stop.set)
        deadline, reply = time.monotonic() + 1, None
        while reply is None and time.monotonic() < deadline:
            try:
                reply = supervisor.runtime_song_recognition(True, run_id=run.run_id)
            except RuntimeNotReady:
                time.sleep(0.01)
        self.assertEqual(reply, {"state": "found"})
        self.assertEqual(requests, [("song_recognition", {"enabled": True})])


if __name__ == "__main__":
    unittest.main()
