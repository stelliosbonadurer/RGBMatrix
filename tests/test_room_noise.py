"""The room's noise (ADR-0030): the store, and the two routes."""

from __future__ import annotations

import tempfile
import threading
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from matrix_controller.pairing import PairingManager
from matrix_controller.room_noise import MAX_BANDS, RoomNoiseStore
from matrix_controller.runtime_transport import RuntimeNotReady
from matrix_controller.web_service import build_handler
from tests import test_web_service  # not its classes, or they'd run here too

BANDS = [[46.0, -98.5], [1000, -110.0]]


def store_in(test: unittest.TestCase) -> RoomNoiseStore:
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return RoomNoiseStore(Path(directory.name) / "state" / "room.json", clock=lambda: 1234.9)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = store_in(self)

    def test_each_source_has_its_own_and_can_be_forgotten(self) -> None:
        self.assertEqual(self.store.snapshot(), {"rooms": {}})
        self.store.save({"source": "usb-mic", "bands": BANDS})
        self.store.save({"source": "bluetooth", "bands": [[50, -150]]})
        again = RoomNoiseStore(self.store.path).snapshot()["rooms"]
        self.assertEqual(again["usb-mic"], {"bands": BANDS, "measured_at": 1234})
        self.assertEqual(set(again), {"usb-mic", "bluetooth"})
        self.assertEqual(set(self.store.save({"source": "usb-mic", "bands": None})["rooms"]), {"bluetooth"})

    def test_bad_requests_change_nothing(self) -> None:
        self.store.save({"source": "usb-mic", "bands": BANDS})
        for payload in (
            [], {}, {"source": "usb-mic"}, {"source": "other", "bands": BANDS}, {"source": ["usb-mic"], "bands": BANDS},
            {"source": "usb-mic", "bands": BANDS, "more": 1},
            *({"source": "usb-mic", "bands": bands} for bands in (
                "loud", [1], [[1]], [["a", 1]], [[100, True]], [[100, float("nan")]], [[0, -90]],
                [[200, -90], [100, -90]], [[100, -300]], [[100, 40]],
                [[index + 1, -90] for index in range(MAX_BANDS + 1)])),
        ):
            with self.subTest(payload=str(payload)[:80]), self.assertRaises(ValueError):
                self.store.save(payload)
        self.assertEqual(self.store.snapshot()["rooms"]["usb-mic"]["bands"], BANDS)

    def test_a_file_that_cant_be_read_is_none_and_gets_replaced(self) -> None:
        self.store.path.parent.mkdir()
        for text in (b"", b"\xff", b"[]", b"[" * 100000, b'{"version":2,"rooms":{}}', b'{"version":1,"rooms":[]}',
                     b'{"version":1,"rooms":{"usb-mic":{"bands":[[1,1e999]],"measured_at":1}}}',
                     b'{"version":1,"rooms":{"usb-mic":{"bands":[[1,-90]],"measured_at":1e999}}}'):
            with self.subTest(text=text[:60]):
                self.store.path.write_bytes(text)
                self.assertEqual(self.store.snapshot(), {"rooms": {}})
        self.assertEqual(set(self.store.save({"source": "usb-mic", "bands": BANDS})["rooms"]), {"usb-mic"})
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)


class RouteTests(unittest.TestCase):
    request = test_web_service.WebServiceTests.request
    PATH = "/api/v1/room-noise"

    def serve(self, store, supervisor=None) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(
            supervisor or test_web_service.FakeSupervisor(), api_token="secret-token", pairing_manager=PairingManager("123456"), room_noise=store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base_url = "http://%s:%d" % server.server_address

    def refused(self, path=None, **kwargs) -> int:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(path or self.PATH, **kwargs)
        caught.exception.close()
        return caught.exception.code

    def test_read_save_and_refusals(self) -> None:
        store = store_in(self)
        self.serve(store)
        payload = {"source": "usb-mic", "bands": BANDS}
        self.assertEqual(self.refused(), 401)
        self.assertEqual(self.refused(method="PUT", payload=payload), 401)
        self.assertEqual(self.refused(method="PUT", payload=payload, token="secret-token",
                                      headers={"Origin": "https://evil.example"}), 403)
        self.assertEqual(self.refused(method="PUT", payload={}, token="secret-token"), 400)
        self.assertEqual(store.snapshot(), {"rooms": {}})
        _, body = self.request(self.PATH, method="PUT", payload=payload, token="secret-token")
        self.assertEqual(body["rooms"]["usb-mic"]["bands"], BANDS)
        self.assertEqual(self.request(self.PATH, token="secret-token")[1], body)
        with mock.patch("matrix_controller.room_noise.write_bytes_atomically", side_effect=OSError):
            self.assertEqual(self.refused(method="PUT", payload=payload, token="secret-token"), 503)

    def test_without_a_store_it_is_unavailable(self) -> None:
        self.serve(None)
        self.assertEqual(self.refused(token="secret-token"), 503)

    def test_the_running_rooms_noise(self) -> None:
        supervisor = test_web_service.FakeSupervisor()
        self.serve(None, supervisor)
        path = "/api/v1/runtime/noise"
        self.assertEqual(self.refused(path + "?run_id=1", token="secret-token"), 501)
        asked = []
        supervisor.runtime_noise = lambda *, run_id: asked.append(run_id) or {"room": [], "layers": {}}
        self.assertEqual(self.refused(path + "?run_id=1"), 401)
        for query in ("", "?run_id=", "?run_id=1&run_id=1", "?run_id=1&more=1", "?layer_id=1"):
            self.assertEqual(self.refused(path + query, token="secret-token"), 400, query)
        self.assertEqual(asked, [])
        self.assertEqual(self.request(path + "?run_id=1", token="secret-token")[1], {"room": [], "layers": {}})
        self.assertEqual(asked, ["1"])

        def not_ready(*, run_id):
            raise RuntimeNotReady("not yet")

        supervisor.runtime_noise = not_ready
        self.assertEqual(self.refused(path + "?run_id=1", token="secret-token"), 503)


if __name__ == "__main__":
    unittest.main()
